"""Multi-patient isolation, monitor sockets, and live-sessions API (plan2 Phase 2)."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.deps import get_deps
from app.main import app
from app.memory.profile_store import PatientContext
from tests.integration.conftest import MAX_FRAMES, _recv_bounded, recv_json, recv_until

P0002 = "P0002"
P0005 = "P0005"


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


def _consume_patient_portal_handshake(ws) -> str:
    ws.send_json(_hello())
    ack = recv_json(ws)
    assert ack["type"] == "hello_ack"
    assert ack["payload"]["restored"] is False
    session_id = ack["payload"]["session_id"]
    assert recv_json(ws)["type"] == "state"
    recv_until(ws, "patient_identified")
    recv_until(ws, "memory_updated")
    assert recv_json(ws)["type"] == "assistant_sentence"
    return session_id


def _monitor_handshake(ws) -> None:
    ws.send_json(_hello())
    assert recv_json(ws)["type"] == "hello_ack"
    recv_until(ws, "conversation_snapshot")


def _find_live(client: TestClient, session_id: str) -> dict:
    resp = client.get("/api/staff/live-sessions")
    assert resp.status_code == 200
    for row in resp.json()["sessions"]:
        if row["session_id"] == session_id:
            return row
    raise AssertionError(f"session {session_id} not in live-sessions")


def _recv_until_turn_summary_no_binary(ws):
    saw_binary = False
    for _ in range(MAX_FRAMES):
        message = _recv_bounded(ws)
        if message.get("type") == "websocket.disconnect":
            raise WebSocketDisconnect(message.get("code", 1000))
        if "bytes" in message:
            saw_binary = True
            continue
        if "text" not in message:
            continue
        msg = json.loads(message["text"])
        if msg["type"] == "turn_summary":
            assert not saw_binary, "monitor received binary TTS before turn_summary"
            return msg
    raise AssertionError("turn_summary did not arrive")


@pytest.fixture
def two_patients(monkeypatch):
    deps = get_deps()
    patients = {
        P0002: PatientContext(
            patient_id=P0002,
            phone="92345678",
            name_zh="李美儀",
            name_en="Lee Mei Yi",
            preferred_call="李太",
            lang_pref="yue",
            consent_memory=True,
        ),
        P0005: PatientContext(
            patient_id=P0005,
            phone="51234567",
            name_zh="鄭家豪",
            name_en="Cheng Ka Ho",
            preferred_call="豪哥",
            lang_pref="yue",
            consent_memory=True,
        ),
    }

    async def get_context(patient_id: str):
        return patients.get(patient_id)

    async def list_memories(patient_id: str):
        return []

    async def search_memories(patient_id: str, query: str, limit: int = 5):
        return []

    monkeypatch.setattr(deps.profile_store, "get_context", get_context)
    monkeypatch.setattr(deps.soft_memory, "list", list_memories)
    monkeypatch.setattr(deps.soft_memory, "search", search_memories)
    return patients


def test_two_patients_get_distinct_sessions_and_live_list(two_patients):
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as ws2:
            sid2 = _consume_patient_portal_handshake(ws2)
        with client.websocket_connect(f"/ws?patient={P0005}") as ws5:
            sid5 = _consume_patient_portal_handshake(ws5)

        assert sid2 != sid5

        resp = client.get("/api/staff/live-sessions")
        assert resp.status_code == 200
        rows = resp.json()["sessions"]
        assert len(rows) == 2
        by_patient = {row["patient_id"]: row for row in rows}
        assert by_patient[P0002]["patient_name"] == "李美儀"
        assert by_patient[P0002]["phone_last4"] == "5678"
        assert by_patient[P0005]["patient_name"] == "鄭家豪"
        assert by_patient[P0005]["phone_last4"] == "4567"


def test_wrong_patient_cannot_resume_others_session(two_patients):
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as ws2:
            sid2 = _consume_patient_portal_handshake(ws2)

        with client.websocket_connect(f"/ws?patient={P0005}&sid={sid2}") as ws5:
            ws5.send_json(_hello(session_id=sid2))
            ack = recv_json(ws5)
            assert ack["type"] == "hello_ack"
            assert ack["payload"]["restored"] is False
            assert ack["payload"]["session_id"] != sid2


def test_monitor_receives_json_not_binary_before_turn_summary(two_patients):
    text_input = {
        "type": "text_input",
        "id": "test-text",
        "ts": 1234567890001,
        "turn_no": None,
        "payload": {"text": "你好"},
    }

    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as part:
            sid = _consume_patient_portal_handshake(part)
            with client.websocket_connect(f"/ws?sid={sid}&role=monitor") as mon:
                _monitor_handshake(mon)
                part.send_json(text_input)
                recv_until(mon, "transcript_final")
                recv_until(mon, "assistant_sentence")
                _recv_until_turn_summary_no_binary(mon)


def test_participant_leave_shows_detached_while_monitor_stays(two_patients):
    with TestClient(app) as client:
        mon_cm = None
        mon = None
        sid = None
        with client.websocket_connect(f"/ws?patient={P0002}") as part:
            sid = _consume_patient_portal_handshake(part)
            mon_cm = client.websocket_connect(f"/ws?sid={sid}&role=monitor")
            mon = mon_cm.__enter__()
            _monitor_handshake(mon)

        row = _find_live(client, sid)
        assert row["status"] == "detached"
        assert row["monitors"] >= 1
        mon_cm.__exit__(None, None, None)


def test_monitor_join_does_not_reactivate_detached_session(two_patients):
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as part:
            sid = _consume_patient_portal_handshake(part)

        assert _find_live(client, sid)["status"] == "detached"

        with client.websocket_connect(f"/ws?sid={sid}&role=monitor") as mon:
            _monitor_handshake(mon)

        assert _find_live(client, sid)["status"] == "detached"


def test_monitor_unknown_session_closes_4404(two_patients):
    with TestClient(app) as client:
        with client.websocket_connect("/ws?sid=sess_no_such&role=monitor") as ws:
            ws.send_json(_hello(session_id="sess_no_such"))
            with pytest.raises(WebSocketDisconnect) as exc:
                recv_json(ws)
            assert exc.value.code == 4404