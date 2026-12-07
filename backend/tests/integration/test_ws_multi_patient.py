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


def test_sessions_get_human_readable_refs(two_patients):
    """Every session carries a 会话编号: assigned at creation, distinct per
    session, present in hello_ack and in the staff live list."""
    import re

    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as ws2:
            ws2.send_json(_hello())
            ack2 = recv_json(ws2)
            sid2 = ack2["payload"]["session_id"]
            ref2 = ack2["payload"]["session_ref"]
        with client.websocket_connect(f"/ws?patient={P0005}") as ws5:
            ws5.send_json(_hello())
            ack5 = recv_json(ws5)
            sid5 = ack5["payload"]["session_id"]
            ref5 = ack5["payload"]["session_ref"]

        assert re.fullmatch(r"C\d{6}", ref2), ref2
        assert re.fullmatch(r"C\d{6}", ref5), ref5
        assert ref2 != ref5

        resp = client.get("/api/staff/live-sessions")
        rows = {r["session_id"]: r for r in resp.json()["sessions"]}
        assert rows[sid2]["ref"] == ref2
        assert rows[sid5]["ref"] == ref5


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
    """Contract (d) restored: the monitor gets JSON events only — the
    reception tab stays silent; only the patient participant plays TTS."""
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


def _text_input(text: str) -> dict:
    return {
        "type": "text_input",
        "id": "test-text",
        "ts": 1234567890001,
        "turn_no": None,
        "payload": {"text": text},
    }


def _human_takeover(enabled: bool) -> dict:
    return {
        "type": "human_takeover",
        "id": "test-takeover",
        "ts": 1234567890002,
        "turn_no": None,
        "payload": {"enabled": enabled},
    }


def _set_lang_mode(lang_mode: str) -> dict:
    return {
        "type": "set_lang_mode",
        "id": "test-lang",
        "ts": 1234567890003,
        "turn_no": None,
        "payload": {"lang_mode": lang_mode},
    }


def _set_voice_mode(mode: str) -> dict:
    return {
        "type": "set_voice_mode",
        "id": "test-voice-mode",
        "ts": 1234567890004,
        "turn_no": None,
        "payload": {"mode": mode},
    }


def _resume_patient_handshake(ws, session_id: str) -> None:
    ws.send_json(_hello(session_id=session_id))
    ack = recv_json(ws)
    assert ack["type"] == "hello_ack"
    assert ack["payload"]["session_id"] == session_id
    assert ack["payload"]["restored"] is True


def _assert_no_matching_event(
    ws,
    event_type: str,
    predicate,
    *,
    attempts: int = 4,
    timeout: float = 0.35,
) -> None:
    """Other session sockets should stay quiet; short timeouts avoid hanging."""
    for _ in range(attempts):
        try:
            msg = recv_json(ws, timeout=timeout)
        except AssertionError:
            return
        if msg.get("type") == event_type and predicate(msg):
            raise AssertionError(f"unexpected {event_type}: {msg}")


def test_messages_do_not_cross_sessions(two_patients):
    """Phase 5 checklist #2: patient A traffic must not appear on B's monitor."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as p2:
            sid2 = _consume_patient_portal_handshake(p2)
        with client.websocket_connect(f"/ws?patient={P0005}") as p5:
            sid5 = _consume_patient_portal_handshake(p5)

        with client.websocket_connect(f"/ws?patient={P0002}&sid={sid2}") as p2, client.websocket_connect(
            f"/ws?patient={P0005}&sid={sid5}",
        ) as p5, client.websocket_connect(f"/ws?sid={sid2}&role=monitor") as m2, client.websocket_connect(
            f"/ws?sid={sid5}&role=monitor",
        ) as m5:
            _resume_patient_handshake(p2, sid2)
            recv_until(p2, "conversation_snapshot")
            _resume_patient_handshake(p5, sid5)
            recv_until(p5, "conversation_snapshot")
            _monitor_handshake(m2)
            _monitor_handshake(m5)

            p2.send_json(_text_input("MSG-P2-ONLY"))
            recv_until(m2, "transcript_final")
            _assert_no_matching_event(
                m5,
                "transcript_final",
                lambda m: m.get("payload", {}).get("text") == "MSG-P2-ONLY",
            )

            p5.send_json(_text_input("MSG-P5-ONLY"))
            recv_until(m5, "transcript_final")
            _assert_no_matching_event(
                m2,
                "transcript_final",
                lambda m: m.get("payload", {}).get("text") == "MSG-P5-ONLY",
            )


def test_human_takeover_reaches_only_target_participant(two_patients):
    """Phase 5 checklist #3 (backend path): staff message via monitor hits one patient."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as p2:
            sid2 = _consume_patient_portal_handshake(p2)
        with client.websocket_connect(f"/ws?patient={P0005}") as p5:
            sid5 = _consume_patient_portal_handshake(p5)

        with client.websocket_connect(f"/ws?patient={P0002}&sid={sid2}") as p2, client.websocket_connect(
            f"/ws?patient={P0005}&sid={sid5}",
        ) as p5, client.websocket_connect(f"/ws?sid={sid5}&role=monitor") as staff:
            _resume_patient_handshake(p2, sid2)
            recv_until(p2, "conversation_snapshot")
            _resume_patient_handshake(p5, sid5)
            recv_until(p5, "conversation_snapshot")
            _monitor_handshake(staff)

            staff.send_json(_human_takeover(True))
            staff.send_json(_text_input("前台人工消息"))

            msg5, _seen5 = recv_until(p5, "assistant_sentence")
            assert "前台人工消息" in msg5["payload"]["display_text"]

            # TTS audio must still reach the target participant (binary frames),
            # while the staff monitor gets JSON only (plan2 contract d / R6).
            saw_p5_audio = False
            for _ in range(MAX_FRAMES):
                message = _recv_bounded(p5)
                if "bytes" in message:
                    saw_p5_audio = True
                    break
                if message.get("type") == "websocket.disconnect":
                    break
                if "text" in message and json.loads(message["text"])["type"] == "turn_summary":
                    break
            assert saw_p5_audio, "participant got no TTS audio for human reply"

            saw_staff_audio = False
            for _ in range(6):
                try:
                    message = _recv_bounded(staff, timeout=0.5)
                except AssertionError:
                    break  # quiet socket = no audio, which is what we want
                if "bytes" in message:
                    saw_staff_audio = True
                    break
                if message.get("type") == "websocket.disconnect":
                    break
                if "text" in message and json.loads(message["text"])["type"] == "turn_summary":
                    break
            assert not saw_staff_audio, "monitor received TTS audio frames"

            _assert_no_matching_event(
                p2,
                "assistant_sentence",
                lambda m: "前台人工消息" in (m.get("payload", {}).get("display_text") or ""),
            )


def test_patient_refresh_restores_same_session(two_patients):
    """Phase 5 checklist #6: reconnect keeps session id; live list stays one row."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as ws:
            sid2 = _consume_patient_portal_handshake(ws)

        rows = [r for r in client.get("/api/staff/live-sessions").json()["sessions"] if r["patient_id"] == P0002]
        assert len(rows) == 1
        assert rows[0]["session_id"] == sid2

        with client.websocket_connect(f"/ws?patient={P0002}&sid={sid2}") as ws:
            _resume_patient_handshake(ws, sid2)
            recv_until(ws, "conversation_snapshot")

        rows = [r for r in client.get("/api/staff/live-sessions").json()["sessions"] if r["patient_id"] == P0002]
        assert len(rows) == 1
        assert rows[0]["session_id"] == sid2


def test_set_lang_mode_keeps_patient_identity(two_patients):
    """Phase 5 checklist #7: language switch state still carries patient profile."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as ws:
            sid2 = _consume_patient_portal_handshake(ws)
            ws.send_json(_set_lang_mode("yue"))
            st, _seen = recv_until(ws, "state")
            patient = st["payload"]["patient"]
            assert patient["patient_id"] == P0002
            assert patient["name"] == "李美儀"
            assert "phone" not in patient
            assert sid2


def test_set_voice_mode_syncs_state_summary_and_monitors(two_patients):
    """voice_continuous_plan §7.1: voice_mode is server-held session state.

    Participant flip → state broadcast reaches participant + attached monitor,
    the live-sessions summary follows, and a monitor attaching afterwards
    learns the mode from the resume state event.
    """
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as part:
            sid = _consume_patient_portal_handshake(part)
            assert _find_live(client, sid)["voice_mode"] == "traditional"

            with client.websocket_connect(f"/ws?sid={sid}&role=monitor") as mon:
                _monitor_handshake(mon)

                part.send_json(_set_voice_mode("streamline"))
                st_part, _ = recv_until(part, "state")
                assert st_part["payload"]["voice_mode"] == "streamline"
                st_mon, _ = recv_until(mon, "state")
                assert st_mon["payload"]["voice_mode"] == "streamline"
                assert _find_live(client, sid)["voice_mode"] == "streamline"

            with client.websocket_connect(f"/ws?sid={sid}&role=monitor") as mon2:
                mon2.send_json(_hello())
                assert recv_json(mon2)["type"] == "hello_ack"
                st, _ = recv_until(mon2, "state")
                assert st["payload"]["voice_mode"] == "streamline"

            part.send_json(_set_voice_mode("traditional"))
            st_part, _ = recv_until(part, "state")
            assert st_part["payload"]["voice_mode"] == "traditional"
            assert _find_live(client, sid)["voice_mode"] == "traditional"


def test_monitor_cannot_set_voice_mode(two_patients):
    """Monitors are read-only: set_voice_mode from a monitor is rejected and
    the session mode is unchanged."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={P0002}") as part:
            sid = _consume_patient_portal_handshake(part)
            with client.websocket_connect(f"/ws?sid={sid}&role=monitor") as mon:
                _monitor_handshake(mon)
                mon.send_json(_set_voice_mode("streamline"))
                err, _ = recv_until(mon, "error")
                assert err["payload"]["code"] == "BAD_EVENT"
                assert _find_live(client, sid)["voice_mode"] == "traditional"