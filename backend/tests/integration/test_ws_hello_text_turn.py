"""Integration test: hello and text turn via WebSocket."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app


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

            # Expect state: thinking
            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "thinking"

            # Expect assistant_sentence (echo)
            msg = websocket.receive_json()
            assert msg["type"] == "assistant_sentence"
            assert "Test message" in msg["payload"]["display_text"]

            # Expect turn_summary
            msg = websocket.receive_json()
            assert msg["type"] == "turn_summary"
            assert msg["payload"]["summary"]["turn_no"] == 1

            # Expect state: idle
            msg = websocket.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["phase"] == "idle"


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
