"""Regression: a proposed action must stay on session.pending so continuous
mode's follow-up state events don't wipe the confirmation card (C086751)."""
from __future__ import annotations

import pytest

from app.domain.actions import ActionService
from app.domain.repo import Repository
from app.protocol.views import ActionLine, ActionView
from app.runtime.session import SessionState


def _view() -> ActionView:
    return ActionView(
        action_id="",
        version=1,
        kind="book",
        title="确认预约",
        lines=[ActionLine(label="医生", value="陈伟")],
        status="pending",
        payload_hash="",
        expires_at="",
    )


@pytest.mark.asyncio
async def test_propose_sets_session_pending(tmp_path):
    repo = Repository(tmp_path / "t.db")
    await repo.initialize()
    service = ActionService(repo, clinic_data={})
    state = SessionState(session_id="s1")
    # offered_slots validation is bypassed by proposing a "cancel" (only needs ref)
    await service.propose(state, "cancel", {"ref": "R1"}, _view())

    assert state.pending is not None
    assert state.pending["title"] == "确认预约"
    # Must be plain-dict (json.dumps-serializable) for the outbox.
    import json
    json.dumps(state.pending, ensure_ascii=False)


@pytest.mark.asyncio
async def test_build_state_carries_pending_after_propose(tmp_path):
    """The state event emitted by every subsequent turn keeps the card."""
    from app.runtime.turn import TurnPipeline, Dependencies
    from app.runtime.history import History

    repo = Repository(tmp_path / "t2.db")
    await repo.initialize()
    service = ActionService(repo, clinic_data={})
    state = SessionState(session_id="s2")
    await service.propose(state, "cancel", {"ref": "R1"}, _view())

    # Minimal pipeline just to reach _build_state; deps unused by _build_state.
    deps = Dependencies(
        settings=None, llm=None, asr=None, tts=None, embedder=None,
        profile_store=None, soft_memory=None, action_service=service,
        router=None, skill_registry=None, tool_registry=None,
        knowledge_index=None, clinic_data={}, guard=None,
    )
    pipeline = TurnPipeline(state, lambda *a, **k: None, deps, History())
    payload = pipeline._build_state("transcribing")
    assert payload["pending"] is not None
    assert payload["pending"]["title"] == "确认预约"
