"""Streamline follow-up clips and per-turn language/script alignment.

Drives the real SessionRuntime + TurnPipeline with mock providers.
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.providers.base import AsrResult, Done, TextDelta, Usage
from app.runtime.turn import AudioInput
from tests.integration.conftest import recv_json
from tests.integration.test_barge_in_cancels import (
    _drain_hello,
    _hello,
    _slow_demo_llm,
    _start_turn_and_wait_thinking,
)
from tests.integration.test_session_memory import (
    RecordingLLM,
    _build_deps,
    _make_session,
)

PCM = b"\x00\x00" * 8000  # 0.5 s of silence; the mock ASR ignores audio


class SlowLLM(RecordingLLM):
    """Holds each reply long enough for a follow-up clip to arrive."""

    def __init__(self, replies, delay_s=0.3):
        super().__init__(replies)
        self.delay_s = delay_s

    async def stream(self, messages, tools, *, temperature=0.2, max_tokens=600):
        self.prompts.append([(m.role, m.content) for m in messages])
        await asyncio.sleep(self.delay_s)
        yield TextDelta(text=self._replies.pop(0) if self._replies else "OK.")
        yield Usage(prompt_tokens=10, completion_tokens=5)
        yield Done(finish_reason="stop")


async def _streamline_session(tmp_path, replies):
    deps = await _build_deps(tmp_path, replies=[])
    deps.llm = SlowLLM(replies)
    session = _make_session(deps)
    session.state.voice_mode = "streamline"
    return session, deps


async def _settle(session):
    for _ in range(50):
        tasks = [t for t in (session._precheck_task, session._current_turn) if t and not t.done()]
        if not tasks:
            return
        await asyncio.gather(*tasks, return_exceptions=True)


def _user_messages(llm: RecordingLLM, index: int = -1) -> list[str]:
    return [text for role, text in llm.dialogue(index) if role == "user"]


@pytest.mark.asyncio
async def test_blank_followup_does_not_cancel_the_turn(tmp_path):
    """Production case (C028163): noise during thinking used to cancel the
    turn and the caller had to say it again."""
    session, deps = await _streamline_session(tmp_path, ["Sure, which branch?"])

    deps.asr.enqueue("I want to book a check-up.")
    await session.submit_audio(PCM)
    await asyncio.sleep(0.05)  # turn is now waiting on the LLM
    turn = session.pipeline.active_turn
    assert turn is not None

    deps.asr.enqueue("")  # the VAD fired on noise
    await session.submit_audio(PCM)
    await _settle(session)

    assert not turn.cancelled
    assert "followup_empty_ignored" in turn.trace.flags
    said = [text for text, _lang, _voice in deps.tts.recorded_calls]
    assert any("which branch" in text for text in said), said
    await session.close()


@pytest.mark.asyncio
async def test_real_followup_preempts_and_merges_split_sentence(tmp_path):
    """A pause split one sentence into two clips: the second cancels the
    unanswered first turn and both halves reach the LLM as one message."""
    # The preempted stream is cancelled before it pops a reply.
    session, deps = await _streamline_session(tmp_path, ["Booked for Monday?"])

    deps.asr.enqueue("I want to book for my grandma.")
    await session.submit_audio(PCM)
    await asyncio.sleep(0.05)
    first = session.pipeline.active_turn

    deps.asr.enqueue("Next Monday morning.")
    await session.submit_audio(PCM)
    await _settle(session)

    assert first.cancelled
    assert _user_messages(deps.llm) == ["I want to book for my grandma. Next Monday morning."]
    said = [text for text, _lang, _voice in deps.tts.recorded_calls]
    assert said and "Booked for Monday?" in said[-1], said
    await session.close()


@pytest.mark.asyncio
async def test_traditional_mode_starts_turn_immediately(tmp_path):
    session, deps = await _streamline_session(tmp_path, ["one", "two"])
    session.state.voice_mode = "traditional"

    deps.asr.enqueue("First question.")
    await session.submit_audio(PCM)
    await asyncio.sleep(0.05)
    first = session.pipeline.active_turn

    deps.asr.enqueue("")
    await session.submit_audio(PCM)
    await _settle(session)

    assert first.cancelled
    assert session._precheck_task is None
    await session.close()


@pytest.mark.asyncio
async def test_blank_clip_after_barge_in_repeats_open_question(tmp_path):
    session, deps = await _streamline_session(tmp_path, ["Sure. Which branch would you prefer?"])
    deps.llm.delay_s = 0

    deps.asr.enqueue("I want to book a check-up.")
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))
    deps.tts.recorded_calls.clear()

    deps.asr.enqueue("")
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64, after_barge_in=True))
    said = [text for text, _lang, _voice in deps.tts.recorded_calls]
    assert any("Which branch would you prefer?" in text for text in said), said

    # Without a barge-in, blank clips stay silent in streamline.
    deps.tts.recorded_calls.clear()
    deps.asr.enqueue("")
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))
    assert deps.tts.recorded_calls == []
    await session.close()


# ====================
# Transcript script follows the decided spoken language
# ====================


class LabelledASR:
    """Auto pass returns a fixed label; fixed passes return per-dialect scores."""

    supports_auto_lang = True
    supports_hints = False

    def __init__(self, text, lang, fixed=None):
        self.text = text
        self.lang = lang
        self.fixed = fixed or {}

    async def transcribe(self, wav, spec, hints):
        if spec.mode == "fixed":
            text, conf = self.fixed[spec.lang]
            return AsrResult(text=text, lang=spec.lang, confidence=conf, provider_ms=10)
        return AsrResult(text=self.text, lang=self.lang, confidence=0.9, provider_ms=10)


async def _run_auto_turn(tmp_path, asr) -> tuple[dict, object]:
    deps = await _build_deps(tmp_path, replies=["好的。"])
    deps.asr = asr
    session = _make_session(deps)
    session.state.lang_mode = "auto"
    events: list[tuple[str, dict]] = []

    async def record(event_type, payload, turn_no=None):
        events.append((event_type, payload))

    session.pipeline.emit = record
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))
    finals = [p for t, p in events if t == "transcript_final"]
    await session.close()
    return finals[-1], session


@pytest.mark.asyncio
async def test_switch_request_bubble_renders_simplified(tmp_path):
    """Production case (C690588): the reply switched to Mandarin but the
    caller's own bubble stayed Traditional."""
    final, session = await _run_auto_turn(
        tmp_path, LabelledASR("你能用普通話回答我嗎？我聽不懂廣東話。", "yue")
    )
    assert final == {"text": "你能用普通话回答我吗？我听不懂广东话。", "lang": "zh"}
    assert session.state.last_user_lang == "zh"


@pytest.mark.asyncio
async def test_mandarin_mislabelled_cantonese_is_arbitrated(tmp_path):
    """Production case: Mandarin "你好，你還聽到我嗎" labelled yue got a
    Cantonese reply. The fixed zh-CN pass is clearly more confident."""
    asr = LabelledASR(
        "你好，你還聽到我嗎？",
        "yue",
        fixed={"yue": ("你好，你還聽到我嗎？", 0.55), "zh": ("你好，你还听得到我吗？", 0.92)},
    )
    final, session = await _run_auto_turn(tmp_path, asr)
    assert final == {"text": "你好，你还听得到我吗？", "lang": "zh"}
    assert session.state.last_user_lang == "zh"


@pytest.mark.asyncio
async def test_cantonese_bubble_stays_traditional(tmp_path):
    """Cantonese markers settle the dialect: no arbitration, Traditional bubble."""
    final, _ = await _run_auto_turn(tmp_path, LabelledASR("我想約陳醫生呀", "yue"))
    assert final == {"text": "我想約陳醫生呀", "lang": "yue"}


# ====================
# WebSocket contract: streamline audio_start no longer cancels
# ====================


def _set_voice_mode(mode: str) -> dict:
    return {
        "type": "set_voice_mode",
        "id": "test-voice-mode",
        "ts": 1234567890004,
        "turn_no": None,
        "payload": {"mode": mode},
    }


@pytest.mark.asyncio
async def test_streamline_audio_start_does_not_cancel(monkeypatch):
    _slow_demo_llm(monkeypatch)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())
            _drain_hello(websocket)
            websocket.send_json(_set_voice_mode("streamline"))
            while True:
                msg = recv_json(websocket)
                if msg["type"] == "state" and msg["payload"].get("voice_mode") == "streamline":
                    break

            _start_turn_and_wait_thinking(websocket, "First message")
            websocket.send_json({
                "type": "audio_start",
                "id": "test-audio",
                "ts": 1234567890002,
                "turn_no": None,
                "payload": {"format": "pcm16", "sample_rate": 16000},
            })
            websocket.send_json({
                "type": "audio_cancel",
                "id": "test-cancel",
                "ts": 1234567890003,
                "turn_no": None,
                "payload": {},
            })
            seen = []
            while True:
                msg = recv_json(websocket)
                seen.append(msg["type"])
                if msg["type"] == "turn_summary":
                    break
            assert "turn_cancelled" not in seen
            assert "cancelled" not in msg["payload"]["summary"]["flags"]
