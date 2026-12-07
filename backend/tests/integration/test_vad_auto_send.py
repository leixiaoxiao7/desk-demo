"""Integration test: VAD auto-send with pre-roll.

Two paths are covered:
  * VAD on  — the browser sends ``audio_start`` carrying a pre-roll buffer so
              the first syllable is not clipped.
  * VAD off — the browser streams binary audio frames between ``audio_start``
              and ``audio_end`` (plain push-to-talk).

Both clips must exceed the 300 ms accidental-tap guard in ``app/api/ws.py``;
a shorter clip is intentionally dropped and produces no turn at all.
"""
import base64

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.protocol.frames import KIND_CLIENT_AUDIO, pack_frame
from tests.integration.conftest import recv_json

# 500 ms of 16 kHz mono PCM16 = 16000 bytes. Comfortably above the 300 ms
# guard, so the pipeline treats it as a real attempt rather than a stray tap.
CLIP_BYTES = 16000
FRAME_BYTES = 640  # 20 ms per frame, matching the browser capture chunk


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


def _stream_audio(websocket, total_bytes: int) -> None:
    """Push ``total_bytes`` of PCM16 as client binary frames."""
    seq = 0
    for offset in range(0, total_bytes, FRAME_BYTES):
        chunk = b"\x00" * min(FRAME_BYTES, total_bytes - offset)
        websocket.send_bytes(pack_frame(KIND_CLIENT_AUDIO, 0, seq, 0, chunk))
        seq += 1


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

    monkeypatch.setattr(settings, "continuous_mode", True)
    monkeypatch.setattr(settings, "noise_floor_multiplier", 3.5)
    monkeypatch.setattr(settings, "playback_threshold_multiplier", 9.0)
    monkeypatch.setattr(settings, "barge_in_duration_ms", 320)
    monkeypatch.setattr(settings, "speech_end_ms", 450)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            hello_ack, _, _ = _drain_hello(websocket)
            assert hello_ack["type"] == "hello_ack"
            caps = hello_ack["payload"]["capabilities"]
            assert caps["continuous_mode"] is True
            assert caps["barge_in_vad"] is True
            vad = hello_ack["payload"].get("vad_config", {})
            assert vad.get("speech_end_ms") == 450
            assert vad.get("noise_floor_multiplier") == 3.5
            assert vad.get("playback_threshold_multiplier") == 9.0
            assert vad.get("playback_duration_ms") == 320

            # Pre-roll only: the guard must still see a clip long enough to
            # count as a real attempt.
            websocket.send_json(_audio_start_with_pre_roll(b"\x00" * CLIP_BYTES))
            websocket.send_json(_audio_end())

            summary, seen = _collect_until_turn_summary(websocket)
            _assert_completed_turn(summary, seen)


@pytest.mark.asyncio
async def test_vad_flag_off_behavior_unchanged(monkeypatch):
    """Test that flag-off push-to-talk still produces a completed turn."""
    from app.config import settings

    monkeypatch.setattr(settings, "continuous_mode", False)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            hello_ack, _, _ = _drain_hello(websocket)
            assert hello_ack["type"] == "hello_ack"
            capabilities = hello_ack["payload"].get("capabilities", {})
            assert capabilities.get("continuous_mode", False) is False

            # Push-to-talk: audio arrives as binary frames, not pre-roll.
            websocket.send_json(_audio_start())
            _stream_audio(websocket, CLIP_BYTES)
            websocket.send_json(_audio_end())

            summary, seen = _collect_until_turn_summary(websocket)
            _assert_completed_turn(summary, seen)


@pytest.mark.asyncio
async def test_short_clip_is_dropped_without_a_turn(monkeypatch):
    """A sub-300 ms clip is an accidental tap: no turn, no hang.

    This is the regression that used to block the whole suite: the server
    silently skipped the clip and the helper waited forever for a turn that
    was never created.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "continuous_mode", False)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            _drain_hello(websocket)

            # 200 ms — below the guard.
            websocket.send_json(_audio_start())
            _stream_audio(websocket, 6400)
            websocket.send_json(_audio_end())

            # The socket must stay open and silent rather than emit a turn.
            with pytest.raises(AssertionError, match="No frame arrived"):
                recv_json(websocket, timeout=1.0)