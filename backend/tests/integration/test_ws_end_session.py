"""WebSocket end_session and session_ended multi-client behavior."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.deps import get_deps
from app.main import app
from app.memory.profile_store import PatientContext
from app.memory.soft import MemoryHit
from tests.integration.conftest import recv_json, recv_until

PATIENT_ID = "P0002"


def _hello(session_id: str | None = None) -> dict:
    payload: dict = {
        "lang_mode": "auto",
        "client": {"ua": "test", "sample_rate": 16000},
    }
    if session_id:
        payload["session_id"] = session_id
    return {
        "type": "hello",
        "id": "test-hello",
        "ts": 1234567890000,
        "turn_no": None,
        "payload": payload,
    }


def _consume_new_session_handshake(ws) -> dict:
    ws.send_json(_hello())
    ack = recv_json(ws)
    assert ack["type"] == "hello_ack"
    assert recv_json(ws)["type"] == "state"
    assert recv_json(ws)["type"] == "assistant_sentence"
    return ack


def _consume_resume_handshake(ws) -> dict:
    ws.send_json(_hello())
    ack = recv_json(ws)
    assert ack["type"] == "hello_ack"
    recv_until(ws, "conversation_snapshot")
    return ack


def _end_session(ws, ended_by: str = "patient") -> None:
    ws.send_json({
        "type": "end_session",
        "id": "end-1",
        "ts": 1234567890001,
        "turn_no": None,
        "payload": {"ended_by": ended_by},
    })


@pytest.fixture
def seeded_patient(monkeypatch):
    """One patient and soft memory without touching the demo database."""
    deps = get_deps()
    context = PatientContext(
        patient_id=PATIENT_ID,
        phone="92345678",
        name_zh="李美儀",
        name_en="Lee Mei Yi",
        preferred_call="李太",
        lang_pref="yue",
        consent_memory=True,
    )

    async def get_context(patient_id: str):
        return context if patient_id == PATIENT_ID else None

    async def list_memories(patient_id: str):
        if patient_id != PATIENT_ID:
            return []
        return [MemoryHit(id="soft:1", text="通常去沙田分店", created_at="2026-12-01")]

    monkeypatch.setattr(deps.profile_store, "get_context", get_context)
    monkeypatch.setattr(deps.soft_memory, "list", list_memories)
    return context


def test_end_session_broadcasts_to_every_client():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            ack1 = _consume_new_session_handshake(ws1)
            sid = ack1["payload"]["session_id"]

            with client.websocket_connect(f"/ws?sid={sid}") as ws2:
                _consume_resume_handshake(ws2)

                _end_session(ws1)
                ended1 = recv_until(ws1, "session_ended")[0]
                ended2 = recv_until(ws2, "session_ended")[0]

                assert ended1["payload"]["session_id"] == sid
                assert ended2["payload"]["session_id"] == sid
                assert ended1["payload"]["ended_by"] == "patient"
                assert ended2["payload"]["ended_by"] == "patient"


def test_events_after_end_are_rejected():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            sid = _consume_new_session_handshake(ws1)["payload"]["session_id"]

            with client.websocket_connect(f"/ws?sid={sid}") as ws2:
                _consume_resume_handshake(ws2)
                _end_session(ws1)
                recv_until(ws1, "session_ended")
                recv_until(ws2, "session_ended")

                ws2.send_json({
                    "type": "text_input",
                    "id": "t1",
                    "ts": 1234567890002,
                    "turn_no": None,
                    "payload": {"text": "hello after end"},
                })
                err = recv_until(ws2, "error")[0]
                assert err["payload"]["code"] == "SESSION_ENDED"


def test_end_session_is_idempotent():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            _consume_new_session_handshake(ws)
            _end_session(ws)
            recv_until(ws, "session_ended")
            _end_session(ws)
            ws.send_json({
                "type": "ping",
                "id": "ping-1",
                "ts": 1234567890003,
                "turn_no": None,
                "payload": {},
            })
            pong, seen = recv_until(ws, "pong")
            assert pong["type"] == "pong"
            assert not any(e["type"] == "session_ended" for e in seen[1:])


def test_hello_with_ended_sid_starts_new_session():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            old_sid = _consume_new_session_handshake(ws1)["payload"]["session_id"]

            with client.websocket_connect(f"/ws?sid={old_sid}") as ws2:
                _consume_resume_handshake(ws2)
                _end_session(ws1)
                recv_until(ws1, "session_ended")
                recv_until(ws2, "session_ended")

        with client.websocket_connect(f"/ws?sid={old_sid}") as ws3:
            ack = _consume_new_session_handshake(ws3)
            assert ack["payload"]["restored"] is False
            assert ack["payload"]["session_id"] != old_sid


def test_joiner_actions_broadcast():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            sid = _consume_new_session_handshake(ws1)["payload"]["session_id"]

            with client.websocket_connect(f"/ws?sid={sid}") as ws2:
                _consume_resume_handshake(ws2)

                ws2.send_json({
                    "type": "set_lang_mode",
                    "id": "lang-1",
                    "ts": 1234567890004,
                    "turn_no": None,
                    "payload": {"lang_mode": "zh"},
                })

                state, _ = recv_until(ws1, "state")
                assert state["payload"]["lang_mode"] == "zh"


def test_text_input_echoes_transcript_to_other_clients():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            sid = _consume_new_session_handshake(ws1)["payload"]["session_id"]

            with client.websocket_connect(f"/ws?sid={sid}") as ws2:
                _consume_resume_handshake(ws2)

                ws1.send_json({
                    "type": "text_input",
                    "id": "text-1",
                    "ts": 1234567890005,
                    "turn_no": None,
                    "payload": {"text": "我想预约"},
                })

                transcript, _ = recv_until(ws2, "transcript_final")
                assert transcript["payload"]["text"] == "我想预约"


def test_patient_bound_when_joining_anonymous_session(seeded_patient):
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws1:
            sid = _consume_new_session_handshake(ws1)["payload"]["session_id"]

            with client.websocket_connect(f"/ws?sid={sid}&patient={PATIENT_ID}") as ws2:
                _consume_resume_handshake(ws2)

                identified, _ = recv_until(ws1, "patient_identified")
                assert identified["payload"]["profile"]["preferred_call"] == "李太"