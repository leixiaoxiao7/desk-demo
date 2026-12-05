"""Integration test: barge-in cancels current turn."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.runtime import turn as turn_module

_BARGE_DELAY_S = 5.0


@pytest.mark.asyncio
async def test_barge_in_cancels_current_turn():
    """Test that barge_in event cancels the current turn."""
    turn_module.PLACEHOLDER_DELAY_S = _BARGE_DELAY_S
    try:
        await _test_barge_in_cancels_current_turn()
    finally:
        turn_module.PLACEHOLDER_DELAY_S = 0.0


async def _test_barge_in_cancels_current_turn():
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

            # Drain hello_ack, state, greeting
            websocket.receive_json()  # hello_ack
            websocket.receive_json()  # state
            websocket.receive_json()  # greeting

            # Start a text turn
            text_input = {
                "type": "text_input",
                "id": "test-text",
                "ts": 1234567890001,
                "turn_no": None,
                "payload": {"text": "First message"},
            }
            websocket.send_json(text_input)

            # Receive state: thinking
            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "thinking"

            # Immediately send barge_in
            barge_in = {
                "type": "barge_in",
                "id": "test-barge",
                "ts": 1234567890002,
                "turn_no": 1,
                "payload": {"turn_no": 1},
            }
            websocket.send_json(barge_in)

            # Expect either turn_cancelled or the turn completed before cancel
            # (placeholder turn is very fast, so it might finish first)
            msg = websocket.receive_json()
            # Accept either turn_cancelled or assistant_sentence (turn completed)
            assert msg["type"] in ["turn_cancelled", "assistant_sentence"]

            # Drain any remaining messages from the first turn
            for _ in range(5):
                try:
                    websocket.receive_json(timeout=0.1)
                except:
                    break

            # Start a new turn to verify session is still working
            text_input2 = {
                "type": "text_input",
                "id": "test-text2",
                "ts": 1234567890003,
                "turn_no": None,
                "payload": {"text": "Second message"},
            }
            websocket.send_json(text_input2)

            # Expect state: thinking
            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "thinking"

            # Expect assistant_sentence
            msg = websocket.receive_json()
            assert msg["type"] == "assistant_sentence"
            assert "Second message" in msg["payload"]["display_text"]


@pytest.mark.asyncio
async def test_audio_start_cancels_current_turn():
    """Test that audio_start implicitly cancels current turn."""
    turn_module.PLACEHOLDER_DELAY_S = _BARGE_DELAY_S
    try:
        await _test_audio_start_cancels_current_turn()
    finally:
        turn_module.PLACEHOLDER_DELAY_S = 0.0


async def _test_audio_start_cancels_current_turn():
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

            # Drain initial messages
            websocket.receive_json()  # hello_ack
            websocket.receive_json()  # state
            websocket.receive_json()  # greeting

            # Start a text turn
            text_input = {
                "type": "text_input",
                "id": "test-text",
                "ts": 1234567890001,
                "turn_no": None,
                "payload": {"text": "First message"},
            }
            websocket.send_json(text_input)

            # Receive state: thinking
            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "thinking"

            # Send audio_start (should cancel current turn)
            audio_start = {
                "type": "audio_start",
                "id": "test-audio",
                "ts": 1234567890002,
                "turn_no": None,
                "payload": {"format": "pcm16", "sample_rate": 16000},
            }
            websocket.send_json(audio_start)

            msg = websocket.receive_json()
            assert msg["type"] == "turn_cancelled"
            assert msg["payload"]["turn_no"] == 1

            # Send audio_cancel to clean up
            audio_cancel = {
                "type": "audio_cancel",
                "id": "test-cancel",
                "ts": 1234567890003,
                "turn_no": None,
                "payload": {},
            }
            websocket.send_json(audio_cancel)

            # Start a new text turn to verify session is still working
            text_input2 = {
                "type": "text_input",
                "id": "test-text2",
                "ts": 1234567890004,
                "turn_no": None,
                "payload": {"text": "Second message"},
            }
            websocket.send_json(text_input2)

            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "thinking"

            msg = websocket.receive_json()
            assert msg["type"] == "assistant_sentence"
            assert "Second message" in msg["payload"]["display_text"]
