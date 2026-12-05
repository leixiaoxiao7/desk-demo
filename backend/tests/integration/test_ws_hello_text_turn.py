"""Integration test: hello and text turn via WebSocket."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.integration.conftest import recv_json


@pytest.mark.asyncio
async def test_hello_and_text_turn():
    """Test WebSocket hello handshake and one text turn."""
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            # Send hello
            hello = {
                "type": "hello",
                "id": "test-hello",
                "ts": 1234567890000,
                "turn_no": None,
                "payload": {
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            websocket.send_json(hello)

            # Expect hello_ack
            msg = websocket.receive_json()
            assert msg["type"] == "hello_ack"
            assert msg["payload"]["restored"] is False
            session_id = msg["payload"]["session_id"]
            assert session_id.startswith("sess_")

            # Expect initial state
            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "idle"
            assert msg["payload"]["lang_mode"] == "en"

            # Expect greeting
            msg = websocket.receive_json()
            assert msg["type"] == "assistant_sentence"
            assert "Hello" in msg["payload"]["display_text"]

            # Send text input
            text_input = {
                "type": "text_input",
                "id": "test-text",
                "ts": 1234567890001,
                "turn_no": None,
                "payload": {"text": "Test message"},
            }
            websocket.send_json(text_input)

            # Collect events until turn_summary. The pipeline interleaves
            # JSON events with binary TTS frames, so receive with the
            # helper that skips binary audio.
            events = []
            while True:
                msg = recv_json(websocket)
                if msg["type"] == "error":
                    pytest.fail(f"Received error: {msg['payload']}")
                events.append(msg)
                if msg["type"] == "turn_summary":
                    break

            # After turn_summary the pipeline returns to idle.
            for _ in range(5):
                msg = recv_json(websocket)
                events.append(msg)
                if msg["type"] == "state" and msg["payload"]["phase"] == "idle":
                    break

            # Verify required events in order
            event_types = [e["type"] for e in events]

            # Must have: thinking state, route_selected, at least one assistant_sentence, turn_summary
            assert "state" in event_types, f"Missing state event in {event_types}"
            assert any(e["type"] == "state" and e["payload"]["phase"] == "thinking" for e in events), f"Missing thinking state in {events}"
            assert "route_selected" in event_types, f"Missing route_selected in {event_types}"
            assert "assistant_sentence" in event_types, f"Missing assistant_sentence in {event_types}"
            assert "turn_summary" in event_types, f"Missing turn_summary in {event_types}"
            assert any(e["type"] == "state" and e["payload"]["phase"] == "idle" for e in events), f"Missing final idle state in {event_types}"

            # Verify turn_summary content
            summary = next(e for e in events if e["type"] == "turn_summary")
            assert summary["payload"]["summary"]["turn_no"] == 1
            assert summary["payload"]["summary"]["skill"] is not None, "turn_summary missing skill"
            assert summary["payload"]["summary"]["route_method"] is not None, "turn_summary missing route_method"


@pytest.mark.asyncio
async def test_playback_done_does_not_kill_session():
    """Regression: playback_done after a turn must not end the session.

    The frontend sends playback_done after playing TTS audio; the old
    handler read a nonexistent payload.metrics field, the AttributeError
    escaped the message loop, and every later turn was silently lost.
    """
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            hello = {
                "type": "hello",
                "id": "test-hello",
                "ts": 1234567890000,
                "turn_no": None,
                "payload": {
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            websocket.send_json(hello)
            websocket.receive_json()  # hello_ack
            websocket.receive_json()  # state
            websocket.receive_json()  # greeting

            # Turn 1 completes
            websocket.send_json({
                "type": "text_input",
                "id": "t1",
                "ts": 1234567890001,
                "turn_no": None,
                "payload": {"text": "First message"},
            })
            events = []
            while True:
                msg = recv_json(websocket)
                events.append(msg)
                if msg["type"] == "turn_summary":
                    break

            # Frontend acknowledges playback
            websocket.send_json({
                "type": "playback_done",
                "id": "pb1",
                "ts": 1234567890002,
                "turn_no": 1,
                "payload": {
                    "turn_no": 1,
                    "first_audio_ms": 42,
                    "interrupted": False,
                },
            })

            # Turn 2 must still work on the same connection
            websocket.send_json({
                "type": "text_input",
                "id": "t2",
                "ts": 1234567890003,
                "turn_no": None,
                "payload": {"text": "Second message"},
            })
            turn2 = []
            while True:
                msg = recv_json(websocket)
                turn2.append(msg)
                if msg["type"] == "turn_summary":
                    break
            assert msg["payload"]["summary"]["turn_no"] == 2
            assert any(e["type"] == "assistant_sentence" for e in turn2)


@pytest.mark.asyncio
async def test_hello_without_session_id():
    """Test that a new session is created when no session_id is provided."""
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            hello = {
                "type": "hello",
                "id": "test-hello",
                "ts": 1234567890000,
                "turn_no": None,
                "payload": {
                    "session_id": None,
                    "lang_mode": "auto",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            websocket.send_json(hello)

            msg = websocket.receive_json()
            assert msg["type"] == "hello_ack"
            assert msg["payload"]["restored"] is False
            assert "session_id" in msg["payload"]


@pytest.mark.asyncio
async def test_text_input_without_hello():
    """Test that text_input without hello returns HELLO_REQUIRED error."""
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            text_input = {
                "type": "text_input",
                "id": "test-text",
                "ts": 1234567890000,
                "turn_no": None,
                "payload": {"text": "Test"},
            }
            websocket.send_json(text_input)

            msg = websocket.receive_json()
            assert msg["type"] == "error"
            assert msg["payload"]["code"] == "HELLO_REQUIRED"
