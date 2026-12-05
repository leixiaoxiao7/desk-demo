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


def _audio_start():
    return {
        "type": "audio_start",
        "id": "test-audio-start",
        "ts": 1234567890001,
        "turn_no": None,
        "payload": {
            "format": "pcm16",
            "sample_rate": 16000,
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
    """Drain and return hello_ack, state, and greeting."""
    return [recv_json(websocket) for _ in range(3)]


def _collect_until_turn_summary(websocket):
    """Collect turn events through completion."""
    seen = []
    while True:
        msg = recv_json(websocket)
        seen.append(msg)
        if msg["type"] == "turn_summary":
            return msg, seen


def _assert_completed_turn(summary, seen):
    assert summary["payload"]["summary"]["turn_no"] == 1
    assert "cancelled" not in summary["payload"]["summary"]["flags"]
    assert any(
        event["type"] == "state"
        and event["payload"]["phase"] == "transcribing"
        for event in seen
    )
    transcripts = [event for event in seen if event["type"] == "transcript_final"]
    assert len(transcripts) == 1


@pytest.mark.asyncio
async def test_vad_auto_send_with_pre_roll(monkeypatch):
    """Test VAD mode: audio_start with pre-roll produces a completed turn."""
    from app.config import settings

    monkeypatch.setattr(settings, "enable_barge_in_vad", True)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            hello_ack, _, _ = _drain_hello(websocket)
            assert hello_ack["type"] == "hello_ack"
            assert hello_ack["payload"]["capabilities"]["barge_in_vad"] is True

            # Send 200 ms pre-roll (6400 bytes = 10 frames at 640 bytes).
            pre_roll = b"\x00" * 6400
            websocket.send_json(_audio_start_with_pre_roll(pre_roll))
            websocket.send_json(_audio_end())

            summary, seen = _collect_until_turn_summary(websocket)
            _assert_completed_turn(summary, seen)


@pytest.mark.asyncio
async def test_vad_flag_off_behavior_unchanged(monkeypatch):
    """Test that flag-off push-to-talk still produces a completed turn."""
    from app.config import settings

    monkeypatch.setattr(settings, "enable_barge_in_vad", False)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            hello_ack, _, _ = _drain_hello(websocket)
            assert hello_ack["type"] == "hello_ack"
            capabilities = hello_ack["payload"].get("capabilities", {})
            assert capabilities.get("barge_in_vad", False) is False

            websocket.send_json(_audio_start())
            websocket.send_json(_audio_end())

            summary, seen = _collect_until_turn_summary(websocket)
            _assert_completed_turn(summary, seen)
