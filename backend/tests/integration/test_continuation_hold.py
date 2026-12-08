"""A pause is not the end of a sentence.

Production case (C436185): the caller hesitated mid-sentence and the
assistant answered the half it had. Endpointing is acoustic and cannot
tell a pause from a finished thought, so in continuous mode every spoken
utterance gets the rest of its pause window before it is answered, and a
caller who resumes inside the window is answered once, in full.
"""
from __future__ import annotations

import asyncio
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app import clock
from app.domain.actions import PendingAction
from app.protocol.views import ActionLine, ActionView
from app.runtime import turn as turn_module
from app.runtime.history import History
from app.runtime.session import SessionState
from app.runtime.turn import AudioInput
from tests.integration.test_session_memory import _build_deps, _make_session
from tests.integration.test_streamline_followup import PCM, _settle


async def _streamline(tmp_path, replies, hold_ms=400):
    deps = await _build_deps(tmp_path, replies=replies)
    deps.settings.turn_hold_ms = hold_ms
    # "嗯" reaches the confirmation fast path, which production always has a
    # service for; this harness defaults it to None.
    deps.action_service = SimpleNamespace(get_pending=lambda _sid: None)
    session = _make_session(deps)
    session.state.voice_mode = "streamline"
    events: list[tuple[str, dict]] = []

    async def record(event_type, payload, turn_no=None):
        events.append((event_type, payload))

    session.pipeline.emit = record
    return session, deps, events


def _flags(events) -> list[str]:
    return [
        flag
        for event_type, payload in events
        if event_type == "turn_summary"
        for flag in payload["summary"]["flags"]
    ]


def _bubbles(events) -> list[str]:
    return [p["text"] for t, p in events if t == "transcript_final"]


def _said(deps) -> list[str]:
    return [text for text, _lang, _voice in deps.tts.recorded_calls]


@pytest.mark.asyncio
async def test_a_finished_sentence_waits_out_the_window(tmp_path):
    session, deps, events = await _streamline(
        tmp_path, ["李太，你好。"], hold_ms=1200
    )

    deps.asr.enqueue("你好，我想预约陈大文医生")
    turn = asyncio.create_task(
        session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))
    )
    await asyncio.sleep(0.2)
    assert _said(deps) == [], "answered before the window expired"
    assert _bubbles(events) == [], "showed a bubble before the window expired"

    await turn
    assert _said(deps) == ["李太，你好。"]
    assert "turn_hold" in _flags(events)
    await session.close()


@pytest.mark.asyncio
async def test_resuming_inside_the_window_is_answered_once(tmp_path):
    """The caller's own case: a complete-looking half, then the rest."""
    session, deps, events = await _streamline(
        tmp_path, ["好的，我帮你预约。"], hold_ms=1200
    )

    deps.asr.enqueue("你帮我预约一个就是擅长的。")
    await session.submit_audio(PCM)
    await asyncio.sleep(0.2)  # inside the window: nothing said yet

    assert _said(deps) == []
    assert _bubbles(events) == []

    deps.asr.enqueue("家庭医学的医生")
    await session.submit_audio(PCM)
    await _settle(session)

    user_said = [text for role, text in deps.llm.dialogue(-1) if role == "user"]
    assert user_said == ["你帮我预约一个就是擅长的。 家庭医学的医生"]
    assert _said(deps) == ["好的，我帮你预约。"]
    # The held clip never got its own bubble, so the merge shows one line.
    assert _bubbles(events) == ["你帮我预约一个就是擅长的。 家庭医学的医生"]
    flags = _flags(events)
    assert "turn_hold" in flags and "merged_followup" in flags
    await session.close()


@pytest.mark.asyncio
async def test_a_hesitation_alone_is_still_answered(tmp_path):
    session, deps, events = await _streamline(
        tmp_path, ["请问有什么可以帮您？"], hold_ms=1000
    )

    deps.asr.enqueue("嗯。")
    await session.submit_audio(PCM)
    await _settle(session)

    assert _said(deps) == ["请问有什么可以帮您？"]
    assert "turn_hold" in _flags(events)
    await session.close()


@pytest.mark.asyncio
async def test_window_counts_the_endpointing_silence(tmp_path):
    """The caller fell silent speech_end_ms before the clip reached us."""
    session, deps, events = await _streamline(tmp_path, ["好的。"], hold_ms=1500)
    deps.settings.speech_end_ms = 700

    deps.asr.enqueue("帮我约陈大文医生")
    # Clip closed 400ms ago, so the caller stopped 1100ms ago: ~400ms left
    # of the 1500ms window, not the 1100ms a clip-anchored wait would give.
    session.state.ingress_timings = {"speech_end": time.time() - 0.4}
    started = time.monotonic()
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))
    elapsed = time.monotonic() - started

    assert 0.25 < elapsed < 0.9, elapsed
    assert "turn_hold" in _flags(events)
    await session.close()


@pytest.mark.asyncio
async def test_traditional_mode_never_holds(tmp_path):
    session, deps, events = await _streamline(tmp_path, ["好的。"], hold_ms=5000)
    session.state.voice_mode = "traditional"

    deps.asr.enqueue("帮我约陈大文医生")
    await asyncio.wait_for(session.submit_audio(PCM), timeout=3)
    await asyncio.wait_for(_settle(session), timeout=3)

    assert "turn_hold" not in _flags(events)
    await session.close()


def _pending_card(session_id: str) -> PendingAction:
    now = clock.now()
    expires = now + timedelta(minutes=5)
    return PendingAction(
        action_id="A581614",
        session_id=session_id,
        kind="book",
        version=1,
        payload={},
        payload_hash="h",
        view=ActionView(
            action_id="A581614",
            version=1,
            kind="book",
            status="pending",
            payload_hash="h",
            expires_at=expires.isoformat(),
            title="Book GP",
            lines=[ActionLine(label="Doctor", value="Dr Chen Wei")],
        ),
        status="pending",
        created_at=now,
        expires_at=expires,
    )


def _pipeline_with_card(pending: PendingAction | None) -> turn_module.TurnPipeline:
    state = SessionState(session_id="hold_test", lang_mode="zh")
    deps = SimpleNamespace(
        action_service=SimpleNamespace(get_pending=lambda _sid: pending)
    )
    return turn_module.TurnPipeline(state, None, deps, History())


class TestPendingCardGuard:
    """A yes to a waiting card executes now; the window would delay it."""

    def test_yes_to_a_waiting_card_is_not_a_pause(self):
        pipeline = _pipeline_with_card(_pending_card("hold_test"))
        assert pipeline._answers_pending_card("嗯。") is True

    def test_without_a_card_it_is_just_speech(self):
        pipeline = _pipeline_with_card(None)
        assert pipeline._answers_pending_card("嗯。") is False

    def test_a_real_request_is_never_a_card_answer(self):
        pipeline = _pipeline_with_card(_pending_card("hold_test"))
        assert pipeline._answers_pending_card("帮我改到星期三") is False
