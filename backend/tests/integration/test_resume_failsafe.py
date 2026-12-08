"""Resuming a session must never leave the client unable to connect.

Production case: a saved pending action made the resume branch import a
module that is not installed, so the socket closed before hello_ack. The
client reconnects with the same session_id, so it retried into the same
failure forever and the patient page stayed on "not connected".

These tests drive the real /ws endpoint; the older expiry test in
test_ws_resume.py only exercised the repository.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.deps import get_deps
from app.main import app
from tests.integration.conftest import recv_json, recv_until


def _hello(event_id: str, session_id: str | None = None) -> dict:
    payload: dict = {
        "lang_mode": "yue",
        "client": {"ua": "test", "sample_rate": 16000},
    }
    if session_id:
        payload["session_id"] = session_id
    return {
        "type": "hello",
        "id": event_id,
        "ts": 1234567890000,
        "turn_no": None,
        "payload": payload,
    }


async def _session_in_database_only(session_id: str) -> None:
    """A session row with no runtime, as after a server restart.

    Closing a socket only detaches the session, which then resumes from
    memory and never touches the branch under test.
    """
    deps = get_deps()
    await deps.session_repo.create_session(session_id, "yue", clock.now().isoformat())


@pytest.mark.asyncio
async def test_resume_clears_a_saved_pending_action_instead_of_failing():
    session_id = "sess_resume_with_pending"
    await _session_in_database_only(session_id)
    deps = get_deps()
    await deps.session_repo.update_session_pending(
        session_id,
        "A581614",
        1,
        "book",
        "pending",
        json.dumps({"doctor_id": "dr_chen_wei"}),
        "hash123",
        (clock.now() + timedelta(minutes=5)).isoformat(),
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello("resume-pending", session_id=session_id))
            ack = recv_json(websocket)
            assert ack["type"] == "hello_ack"
            assert ack["payload"]["restored"] is True
            assert ack["payload"]["session_id"] == session_id

            state, _seen = recv_until(websocket, "state")
            assert state["payload"]["pending"] is None

    snapshot = await deps.session_repo.load_session(session_id)
    assert snapshot.pending is None


@pytest.mark.asyncio
async def test_failed_restore_falls_back_to_a_usable_new_session(monkeypatch):
    session_id = "sess_resume_broken"
    await _session_in_database_only(session_id)

    def _boom():
        raise RuntimeError("restore is broken")

    # The restore branch imports History when it runs, so this only breaks
    # that branch; SessionRuntime holds its own module-level binding and
    # still builds the fallback session.
    monkeypatch.setattr("app.runtime.history.History", _boom)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello("resume-broken", session_id=session_id))
            ack = recv_json(websocket)
            assert ack["type"] == "hello_ack"
            assert ack["payload"]["restored"] is False
            assert ack["payload"]["session_id"] != session_id

            state, _seen = recv_until(websocket, "state")
            assert state["payload"]["phase"] == "idle"
