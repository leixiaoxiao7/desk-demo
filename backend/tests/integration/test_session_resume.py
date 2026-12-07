"""Integration test: session resume after disconnect."""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.integration.conftest import recv_json, recv_until


@pytest.mark.asyncio
async def test_session_resume_within_timeout():
    """Test that session can be resumed within SESSION_RESUME_S window."""
    with TestClient(app) as client:
        # First connection
        with client.websocket_connect("/ws") as ws1:
            # Send hello
            hello = {
                "type": "hello",
                "id": "test-hello-1",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "lang_mode": "yue",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            ws1.send_json(hello)

            # Get session_id
            msg = ws1.receive_json()
            assert msg["type"] == "hello_ack"
            assert msg["payload"]["restored"] is False
            session_id = msg["payload"]["session_id"]

            # Drain initial messages
            ws1.receive_json()  # state
            ws1.receive_json()  # greeting

        # First connection closed, session should be detached

        # Second connection (resume)
        with client.websocket_connect("/ws") as ws2:
            # Send hello with session_id
            hello_resume = {
                "type": "hello",
                "id": "test-hello-2",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "session_id": session_id,
                    "lang_mode": "en",  # Might be different from stored
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            ws2.send_json(hello_resume)

            # Expect hello_ack with restored=true
            msg = ws2.receive_json()
            assert msg["type"] == "hello_ack"
            assert msg["payload"]["restored"] is True
            assert msg["payload"]["session_id"] == session_id

            # Expect state (should have stored lang_mode)
            msg = ws2.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["lang_mode"] == "yue"  # From first connection

            # Expect memory_updated
            msg = ws2.receive_json()
            assert msg["type"] == "memory_updated"

            # NO greeting on resume (verify by trying to receive with timeout)
            # If we get a greeting, this will fail
            # Instead, send a text input and verify we get a response

            text_input = {
                "type": "text_input",
                "id": "test-text",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {"text": "Resumed session test"},
            }
            ws2.send_json(text_input)

            # Collect turn events until turn_summary. The pipeline emits a
            # second thinking state plus route/sentence events between
            # the thinking state and the reply, and interleaves binary TTS
            # frames, so drain with the skipping helper.
            events = []
            while True:
                msg = recv_json(ws2)
                events.append(msg)
                if msg["type"] == "turn_summary":
                    break

            event_types = [e["type"] for e in events]
            assert any(
                e["type"] == "state" and e["payload"].get("phase") == "thinking"
                for e in events
            ), f"Missing thinking state in {event_types}"
            assert "assistant_sentence" in event_types, f"Missing assistant_sentence in {event_types}"


@pytest.mark.asyncio
async def test_resume_restores_conversation():
    """Regression: a page refresh must restore the transcript, not blank it.

    Resuming a detached session sent no conversation_snapshot, so the client
    — which keeps no conversation across page loads — rendered an empty
    transcript. Text input was also never written to the messages table, so
    the user's own lines were missing from every snapshot.
    """
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            ws1.send_json({
                "type": "hello",
                "id": "test-hello-1",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            })

            msg = ws1.receive_json()
            session_id = msg["payload"]["session_id"]
            ws1.receive_json()  # state
            ws1.receive_json()  # greeting

            ws1.send_json({
                "type": "text_input",
                "id": "test-text",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {"text": "I need an appointment"},
            })
            recv_until(ws1, "turn_summary")

        # The user message is written in the background during the turn.
        await asyncio.sleep(1.0)

        with client.websocket_connect("/ws") as ws2:
            ws2.send_json({
                "type": "hello",
                "id": "test-hello-2",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "session_id": session_id,
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            })

            msg = ws2.receive_json()
            assert msg["type"] == "hello_ack"
            assert msg["payload"]["restored"] is True

            snapshot, _ = recv_until(ws2, "conversation_snapshot")
            messages = snapshot["payload"]["messages"]
            assert ("user", "I need an appointment") in [
                (m["role"], m["text"]) for m in messages
            ]
            assert any(m["role"] == "assistant" for m in messages)


@pytest.mark.asyncio
async def test_session_ref_survives_resume():
    """The 会话编号 is assigned once at creation and stays stable across
    reconnects (view switches, page refreshes)."""
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            ws1.send_json({
                "type": "hello",
                "id": "test-hello-1",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            })
            msg = ws1.receive_json()
            session_id = msg["payload"]["session_id"]
            ref = msg["payload"]["session_ref"]
            assert ref

        with client.websocket_connect("/ws") as ws2:
            ws2.send_json({
                "type": "hello",
                "id": "test-hello-2",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "session_id": session_id,
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            })
            msg = ws2.receive_json()
            assert msg["payload"]["restored"] is True
            assert msg["payload"]["session_ref"] == ref


@pytest.mark.asyncio
async def test_resume_replays_the_opening_greeting():
    """The greeting is a real conversation message: reconnecting (view switch,
    page refresh) restores with restored=true, which replays history from the
    DB — the opener must still be there instead of a blank transcript."""
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            ws1.send_json({
                "type": "hello",
                "id": "test-hello-1",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            })
            msg = ws1.receive_json()
            session_id = msg["payload"]["session_id"]
            ws1.receive_json()  # state
            greeting = ws1.receive_json()  # greeting
            assert greeting["type"] == "assistant_sentence"
            greeting_text = greeting["payload"]["display_text"]

        with client.websocket_connect("/ws") as ws2:
            ws2.send_json({
                "type": "hello",
                "id": "test-hello-2",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "session_id": session_id,
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            })
            msg = ws2.receive_json()
            assert msg["payload"]["restored"] is True
            snapshot, _ = recv_until(ws2, "conversation_snapshot")
            texts = [m["text"] for m in snapshot["payload"]["messages"]]
            assert greeting_text in texts, texts


@pytest.mark.asyncio
async def test_session_resume_with_nonexistent_session_id():
    """Test that hello with nonexistent session_id creates new session."""
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            # Send hello with fake session_id
            hello = {
                "type": "hello",
                "id": "test-hello",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "session_id": "sess_nonexistent_12345",
                    "lang_mode": "en",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            websocket.send_json(hello)

            # Expect hello_ack with restored=false (new session created)
            msg = websocket.receive_json()
            assert msg["type"] == "hello_ack"
            assert msg["payload"]["restored"] is False
            # Should get a NEW session_id, not the one we requested
            assert msg["payload"]["session_id"] != "sess_nonexistent_12345"

            # Expect state
            msg = websocket.receive_json()
            assert msg["type"] == "state"

            # Expect greeting (new session)
            msg = websocket.receive_json()
            assert msg["type"] == "assistant_sentence"
            assert "Hello" in msg["payload"]["display_text"]


@pytest.mark.asyncio
async def test_session_state_persists_across_resume():
    """Test that session state (lang_mode) persists across disconnect/resume."""
    with TestClient(app) as client:
        session_id = None

        # First connection: set lang_mode
        with client.websocket_connect("/ws") as ws1:
            hello = {
                "type": "hello",
                "id": "test-hello-1",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "lang_mode": "auto",
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            ws1.send_json(hello)

            msg = ws1.receive_json()
            session_id = msg["payload"]["session_id"]

            ws1.receive_json()  # state
            ws1.receive_json()  # greeting

            # Change lang_mode
            set_lang = {
                "type": "set_lang_mode",
                "id": "test-set-lang",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {"lang_mode": "zh"},
            }
            ws1.send_json(set_lang)

            # Expect state update
            msg = ws1.receive_json()
            assert msg["type"] == "state"
            assert msg["payload"]["lang_mode"] == "zh"

        # Second connection: resume and check lang_mode
        with client.websocket_connect("/ws") as ws2:
            hello_resume = {
                "type": "hello",
                "id": "test-hello-2",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {
                    "session_id": session_id,
                    "lang_mode": "en",  # Different from stored
                    "client": {"ua": "test", "sample_rate": 16000},
                },
            }
            ws2.send_json(hello_resume)

            ws2.receive_json()  # hello_ack

            msg = ws2.receive_json()  # state
            assert msg["type"] == "state"
            # Should have the STORED lang_mode, not the one from hello
            assert msg["payload"]["lang_mode"] == "zh"
