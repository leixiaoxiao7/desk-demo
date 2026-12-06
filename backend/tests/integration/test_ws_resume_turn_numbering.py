"""Turn numbering must continue after a database resume.

A fresh pipeline starts at turn_no 0. If a session restored from the
database keeps that counter, the next turn reuses turn_no 1 and every
message of that turn collides with the stored rows on the
(session_id, turn_no, seq) unique key: the reply shows up live and then
disappears as soon as the client reloads and replays the snapshot.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.ws import get_registry
from app.deps import get_deps
from app.main import app
from app.memory.profile_store import PatientContext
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


@pytest.fixture
def seeded_patient(monkeypatch):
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
        return []

    async def search_memories(patient_id: str, query: str, limit: int = 5):
        return []

    monkeypatch.setattr(deps.profile_store, "get_context", get_context)
    monkeypatch.setattr(deps.soft_memory, "list", list_memories)
    monkeypatch.setattr(deps.soft_memory, "search", search_memories)
    return context


def _start_session(client: TestClient, ws) -> str:
    ws.send_json(_hello())
    ack = recv_json(ws)
    assert ack["type"] == "hello_ack"
    session_id = ack["payload"]["session_id"]
    recv_until(ws, "memory_updated")
    return session_id


def _simulate_restart(session_id: str) -> None:
    """Force the next hello down the database-restore path.

    A disconnected session lingers in the registry's detached map and would
    be resumed from memory (keeping its pipeline), so both maps must go.
    The runtimes are dropped rather than closed: their outbox workers belong
    to the TestClient's event loop, and closing them from the test's loop
    raises "attached to a different loop".
    """
    registry = get_registry()
    registry._sessions.pop(session_id, None)
    registry._detached.pop(session_id, None)
    assert registry.get(session_id) is None
    assert registry.get_detached(session_id) is None


async def _stored_turns(session_id: str) -> list[tuple[int, int, str]]:
    snapshot = await get_deps().session_repo.load_session(session_id)
    if not snapshot:
        return []
    return [
        (int(m["turn_no"]), int(m["seq"]), m["text"]) for m in snapshot.messages
    ]


@pytest.mark.asyncio
async def test_turn_after_database_resume_is_persisted(seeded_patient):
    """A normal turn after a restart must not reuse the stored turn number."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={PATIENT_ID}") as ws:
            session_id = _start_session(client, ws)
            ws.send_json(_text_input("第一轮提问"))
            recv_until(ws, "turn_summary")

        before = await _stored_turns(session_id)
        assert before, "first turn was not stored"
        highest = max(turn for turn, _seq, _text in before)

        _simulate_restart(session_id)

        with client.websocket_connect(f"/ws?patient={PATIENT_ID}&sid={session_id}") as ws:
            ws.send_json(_hello(session_id=session_id))
            ack = recv_json(ws)
            assert ack["payload"]["restored"] is True
            recv_until(ws, "conversation_snapshot")

            ws.send_json(_text_input("恢复之后的提问"))
            recv_until(ws, "turn_summary")

        after = await _stored_turns(session_id)
        assert any(text == "恢复之后的提问" for _t, _s, text in after), (
            "message sent after a database resume was dropped: "
            f"stored rows are {after}"
        )
        assert max(turn for turn, _s, _t in after) > highest


@pytest.mark.asyncio
async def test_human_takeover_reply_after_resume_is_persisted(seeded_patient):
    """The reported bug: a reception reply vanished after leaving the page."""
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={PATIENT_ID}") as ws:
            session_id = _start_session(client, ws)
            ws.send_json(_text_input("你好，我在这里。"))
            recv_until(ws, "turn_summary")

        _simulate_restart(session_id)

        with client.websocket_connect(f"/ws?patient={PATIENT_ID}&sid={session_id}") as part:
            part.send_json(_hello(session_id=session_id))
            recv_json(part)
            recv_until(part, "conversation_snapshot")

            with client.websocket_connect(
                f"/ws?sid={session_id}&role=monitor"
            ) as staff:
                staff.send_json(_hello(session_id=session_id))
                recv_json(staff)
                recv_until(staff, "conversation_snapshot")

                staff.send_json(_human_takeover(True))
                staff.send_json(_text_input("你好这里是医院后台"))
                recv_until(part, "assistant_sentence")

        stored = await _stored_turns(session_id)
        assert any(text == "你好这里是医院后台" for _t, _s, text in stored), (
            f"human reply was not persisted: stored rows are {stored}"
        )

        # The snapshot used to hardcode sender_type "ai", so a restored
        # reception reply came back labelled as the AI agent.
        _simulate_restart(session_id)
        with client.websocket_connect(f"/ws?patient={PATIENT_ID}&sid={session_id}") as again:
            again.send_json(_hello(session_id=session_id))
            recv_json(again)
            snapshot, _ = recv_until(again, "conversation_snapshot")

        reply = next(
            m for m in snapshot["payload"]["messages"] if m["text"] == "你好这里是医院后台"
        )
        assert reply["senderType"] == "human"
