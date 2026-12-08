"""A proposed action's card survives every later state event.

Production case (C086751): the booking card flashed in streamline mode and
was gone after switching back to traditional, because state events carried
``pending: None`` while the action was still awaiting confirmation.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.deps import get_deps
from app.domain.actions import ActionService, PendingAction
from app.main import app
from app.protocol.views import ActionLine, ActionView
from app.runtime.turn import AudioInput
from tests.integration.conftest import recv_json
from tests.integration.test_barge_in_cancels import _hello
from tests.integration.test_session_memory import _build_deps, _make_session
from tests.integration.test_streamline_followup import _set_voice_mode


def _seed_pending(action_service: ActionService, session_id: str, status: str = "pending") -> str:
    now = clock.now()
    expires = now + timedelta(minutes=5)
    view = ActionView(
        action_id="A581614",
        version=1,
        kind="book",
        status=status,
        payload_hash="h",
        expires_at=expires.isoformat(),
        title="Book GP",
        lines=[ActionLine(label="Doctor", value="Dr Chen Wei")],
    )
    action_service._pending[session_id] = PendingAction(
        action_id="A581614",
        session_id=session_id,
        kind="book",
        version=1,
        payload={},
        payload_hash="h",
        view=view,
        status=status,
        created_at=now,
        expires_at=expires,
    )
    return "A581614"


async def _turn_states(tmp_path, voice_mode: str, status: str = "pending") -> list[dict]:
    deps = await _build_deps(tmp_path, replies=["Dr Chen Wei, 11am. Shall I book it?"])
    deps.action_service = ActionService(repo=None, clinic_data={})
    session = _make_session(deps)
    session.state.voice_mode = voice_mode
    _seed_pending(deps.action_service, session.state.session_id, status)
    states: list[dict] = []

    async def record(event_type, payload, turn_no=None):
        if event_type == "state":
            states.append(payload)

    session.pipeline.emit = record
    deps.asr.enqueue("It's Dr Chen Wei.")
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))
    await session.close()
    return states


@pytest.mark.asyncio
@pytest.mark.parametrize("voice_mode", ["streamline", "traditional"])
async def test_turn_state_events_keep_pending_card(tmp_path, voice_mode):
    states = await _turn_states(tmp_path, voice_mode)
    assert [s["phase"] for s in states][-1] == "idle"
    assert all(s["pending"] and s["pending"]["action_id"] == "A581614" for s in states), states


@pytest.mark.asyncio
async def test_expired_action_is_not_shown(tmp_path):
    states = await _turn_states(tmp_path, "streamline", status="expired")
    assert states and all(s["pending"] is None for s in states)


def test_voice_mode_switch_keeps_pending_card():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            ack = websocket.receive_json()
            websocket.receive_json()  # state
            websocket.receive_json()  # greeting
            session_id = ack["payload"]["session_id"]
            action_service = get_deps().action_service
            _seed_pending(action_service, session_id)
            try:
                for mode in ("streamline", "traditional"):
                    websocket.send_json(_set_voice_mode(mode))
                    while True:
                        msg = recv_json(websocket)
                        if msg["type"] == "state" and msg["payload"].get("voice_mode") == mode:
                            break
                    assert msg["payload"]["pending"]["action_id"] == "A581614"
            finally:
                action_service.discard(session_id)
