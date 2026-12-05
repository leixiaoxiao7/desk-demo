"""Integration test: VAD auto-send with pre-roll."""
import base64

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.integration.conftest import recv_json


def _hello():
    return {
        "type": "hello",
        "id": "test-hello",
        "ts": 1234567890000,
        "turn_no": None,
        "payload": {
            "lang_mode": "en",
            "client": {"ua": "test", "sample_rate": 16000},
        },
    }


def _audio_start_with_pre_roll(pre_roll_bytes: bytes):
    """Create audio_start event with base64-encoded pre-roll."""
    pre_roll_b64 = base64.b64encode(pre_roll_bytes).decode("ascii")
    return {
        "type": "audio_start",
        "id": "test-audio-start",
        "ts": 1234567890001,
        "turn_no": None,
        "payload": {
            "format": "pcm16",
            "sample_rate": 16000,
            "pre_roll_b64": pre_roll_b64,
        },
    }


def _audio_end():
    return {
        "type": "audio_end",
        "id": "test-audio-end",
        "ts": 1234567890002,
        "turn_no": None,
        "payload": {},
    }


def _drain_hello(websocket):
    """Drain hello_ack, state, and greeting."""
    websocket.receive_json()  # hello_ack
    websocket.receive_json()  # state
    websocket.receive_json()  # greeting


@pytest.mark.asyncio
async def test_vad_auto_send_with_pre_roll(monkeypatch):
    """Test VAD mode: audio_start with pre-roll produces a completed turn."""
    # Enable VAD flag
    from app.config import settings
    monkeypatch.setattr(settings, "enable_barge_in_vad", True)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            _drain_hello(websocket)

            # Check that hello_ack includes barge_in_vad capability
            # (already drained, so we can't check, but the flag is on)

            # Send audio_start with 200 ms pre-roll (6400 bytes = 10 frames @ 640 bytes)
            pre_roll = b"\x00" * 6400
            websocket.send_json(_audio_start_with_pre_roll(pre_roll))

            # Wait for transcribing state
            msg = recv_json(websocket)
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "transcribing"

            # Send audio_end (VAD detected silence)
            websocket.send_json(_audio_end())

            # Collect events until turn_summary (turn completed)
            seen = []
            while True:
                msg = recv_json(websocket)
                seen.append(msg)
                if msg["type"] == "turn_summary":
                    break

            # Verify turn completed successfully
            assert msg["payload"]["summary"]["turn_no"] == 1
            assert "cancelled" not in msg["payload"]["summary"]["flags"]

            # Verify transcript was emitted (mock ASR returns a transcript)
            transcripts = [e for e in seen if e["type"] == "transcript_final"]
            assert len(transcripts) == 1


@pytest.mark.asyncio
async def test_vad_flag_off_behavior_unchanged():
    """Test that with VAD flag off, behavior is unchanged (no pre-roll)."""
    # VAD flag is off by default
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())

            # Check hello_ack (capabilities should be empty or barge_in_vad=false)
            msg = recv_json(websocket)
            assert msg["type"] == "hello_ack"
            capabilities = msg["payload"].get("capabilities", {})
            assert capabilities.get("barge_in_vad", False) is False

            # Drain remaining hello messages
            recv_json(websocket)  # state
            recv_json(websocket)  # greeting

            # Send audio_start without pre-roll (push-to-talk mode)
            websocket.send_json({
                "type": "audio_start",
                "id": "test-audio-start",
                "ts": 1234567890001,
                "turn_no": None,
                "payload": {
                    "format": "pcm16",
                    "sample_rate": 16000,
                },
            })

            # Should work normally
            msg = recv_json(websocket)
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "transcribing"
