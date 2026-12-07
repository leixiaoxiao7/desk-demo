"""Integration test: barge-in cancels current turn."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.integration.conftest import recv_json

# The mock pipeline finishes a text turn in milliseconds, so a barge-in
# racing it is flaky. Holding the LLM stream open for this long keeps the
# turn in flight until we interrupt it.
LLM_DELAY_S = 0.5


def _slow_demo_llm(monkeypatch):
    """Patch DemoMockLLM.stream to sleep before its first event."""
    from app.providers.mock import DemoMockLLM

    orig_stream = DemoMockLLM.stream

    async def slow_stream(self, messages, tools, *, temperature=0.2, max_tokens=600):
        await asyncio.sleep(LLM_DELAY_S)
        async for event in orig_stream(
            self, messages, tools, temperature=temperature, max_tokens=max_tokens
        ):
            yield event

    monkeypatch.setattr(DemoMockLLM, "stream", slow_stream)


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


def _text_input(event_id: str, text: str):
    return {
        "type": "text_input",
        "id": event_id,
        "ts": 1234567890001,
        "turn_no": None,
        "payload": {"text": text},
    }


def _start_turn_and_wait_thinking(websocket, text: str):
    """Start a text turn and wait for its thinking state."""
    websocket.send_json(_text_input("test-text", text))
    msg = websocket.receive_json()
    assert msg["type"] == "state"
    assert msg["payload"]["phase"] == "thinking"


def _interrupt_and_assert_cancelled(websocket, interrupt: dict) -> list:
    """Send an interrupt event and verify the in-flight turn is cancelled.

    The cancelled turn's finally block emits turn_summary (flags contains
    "cancelled") and the idle state before the turn_cancelled ack.
    barge_in also emits clear_audio before that finally block runs.
    """
    websocket.send_json(interrupt)
    seen = []
    while True:
        msg = recv_json(websocket)
        seen.append(msg)
        if msg["type"] == "turn_cancelled":
            break
    assert msg["payload"]["turn_no"] == 1
    summaries = [e for e in seen if e["type"] == "turn_summary"]
    assert summaries, f"cancelled turn did not emit turn_summary in {[e['type'] for e in seen]}"
    assert "cancelled" in summaries[0]["payload"]["summary"]["flags"]
    return seen


def _run_second_turn_and_assert_complete(websocket):
    """Start another turn and verify it completes normally (turn 2)."""
    websocket.send_json(_text_input("test-text2", "Second message"))
    while True:
        msg = recv_json(websocket)
        if msg["type"] == "turn_summary":
            break
    assert msg["payload"]["summary"]["turn_no"] == 2
    assert "cancelled" not in msg["payload"]["summary"]["flags"]


def _drain_hello(websocket):
    websocket.receive_json()  # hello_ack
    websocket.receive_json()  # state
    websocket.receive_json()  # greeting


@pytest.mark.asyncio
async def test_barge_in_cancels_current_turn(monkeypatch):
    """Test that barge_in event cancels the current turn."""
    _slow_demo_llm(monkeypatch)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            _drain_hello(websocket)

            # Start a text turn
            _start_turn_and_wait_thinking(websocket, "First message")

            # Send barge_in while the turn is still thinking.
            # clear_audio must go out before cancellation finishes.
            seen = _interrupt_and_assert_cancelled(websocket, {
                "type": "barge_in",
                "id": "test-barge",
                "ts": 1234567890002,
                "turn_no": 1,
                "payload": {"turn_no": 1},
            })
            types = [e["type"] for e in seen]
            assert "clear_audio" in types
            assert types.index("clear_audio") < types.index("turn_cancelled")
            assert seen[types.index("clear_audio")]["payload"] == {}
            summary = next(e for e in seen if e["type"] == "turn_summary")
            server_ms = summary["payload"]["summary"]["timings"]["barge_in_server_ms"]
            assert server_ms < 300

            # Session still works: a new turn completes normally.
            _run_second_turn_and_assert_complete(websocket)


@pytest.mark.asyncio
async def test_audio_start_cancels_current_turn(monkeypatch):
    """Test that audio_start implicitly cancels current turn."""
    _slow_demo_llm(monkeypatch)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            _drain_hello(websocket)

            # Start a text turn
            _start_turn_and_wait_thinking(websocket, "First message")

            # Send audio_start: implicitly cancels the in-flight turn.
            _interrupt_and_assert_cancelled(websocket, {
                "type": "audio_start",
                "id": "test-audio",
                "ts": 1234567890002,
                "turn_no": None,
                "payload": {"format": "pcm16", "sample_rate": 16000},
            })

            # Cancel recording without sending audio
            websocket.send_json({
                "type": "audio_cancel",
                "id": "test-cancel",
                "ts": 1234567890003,
                "turn_no": None,
                "payload": {},
            })

            # Session still works: a new turn completes normally.
            _run_second_turn_and_assert_complete(websocket)