"""Integration test for voice turn with mock TTS.

Tests full turn pipeline with SpeechOutput driven by mock LLM.
No real providers, no network calls.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.protocol.events import Lang
from app.providers.mock import MockTTS, ScriptedLLM
from app.providers.base import TextDelta, ToolCall, ToolCallsReady, Done, Usage
from app.voice.lexicon import Lexicon
from app.voice.speech import SpeechOutput


# ====================
# Mock Components
# ====================


@dataclass
class MockSettings:
    """Mock settings."""

    tts_voice_yue: str = "yue-voice"
    tts_voice_en: str = "en-voice"
    tts_voice_zh: str = "zh-voice"
    continuous_mode: bool = False
    asr_min_confidence: float = 0.5


@dataclass
class MockClinic:
    """Mock clinic."""

    def tts_aliases(self, lang: Lang) -> dict[str, str]:
        return {}


class MockOutbox:
    """Mock outbox."""

    def __init__(self):
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.bytes: list[bytes] = []
        self.states: list[str] = []
        self.errors: list[tuple[str, str, dict]] = []

    async def emit(self, event_type: str, payload: dict[str, Any], turn_no: int | None = None):
        self.events.append((event_type, payload))

    async def emit_state(self, phase: str):
        self.states.append(phase)

    async def emit_error(self, code: str, message: str, context: dict | None = None):
        self.errors.append((code, message, context or {}))

    async def send_bytes(self, data: bytes):
        self.bytes.append(data)


@dataclass
class MockDeps:
    """Mock dependencies."""

    tts: MockTTS
    llm: ScriptedLLM
    settings: MockSettings
    clinic: MockClinic
    outbox: MockOutbox


@dataclass
class MockTurn:
    """Mock turn."""

    turn_no: int
    abstain_triggered: bool = False
    timings: dict[str, float] = field(default_factory=dict)


# ====================
# Test Cases
# ====================


@pytest.mark.asyncio
async def test_voice_turn_simple_response():
    """Test simple voice turn: LLM generates text, TTS synthesizes."""
    # Setup
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=1)

    # Script LLM to generate simple response
    llm.add_round([
        TextDelta(text="你好，我係示範醫療集團嘅語音助手。"),
        TextDelta(text="有咩可以幫你？"),
        Done(finish_reason="stop"),
    ])

    # Create SpeechOutput
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    # Simulate LLM streaming
    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # Verify sentences emitted
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert len(sentence_events) >= 1

    # Verify TTS called
    assert len(tts.recorded_calls) >= 1
    assert all(lang == "yue" for _, lang, _ in tts.recorded_calls)

    # Verify audio frames sent
    assert len(outbox.bytes) >= 1

    # Verify state transition to speaking
    assert "speaking" in outbox.states


@pytest.mark.asyncio
async def test_voice_turn_with_tool_call():
    """Test voice turn with tool call (no text between tool calls)."""
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=2)

    # Script: LLM calls tool without text
    llm.add_round([
        ToolCallsReady(
            calls=[
                ToolCall(
                    id="call_1",
                    name="search_knowledge",
                    arguments={"query": "opening hours"},
                )
            ]
        ),
        Done(finish_reason="tool_calls"),
    ])

    speech = SpeechOutput(turn, deps, "en")
    worker_task = asyncio.create_task(speech.worker())

    # Simulate LLM streaming (tool call, no text)
    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # No sentences emitted (tool call only)
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert len(sentence_events) == 0

    # No TTS calls
    assert len(tts.recorded_calls) == 0


@pytest.mark.asyncio
async def test_voice_turn_abstain():
    """Test ABSTAIN marker triggers abstain template."""
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=3)

    # LLM returns ABSTAIN
    llm.add_round([
        TextDelta(text="ABSTAIN"),
        Done(finish_reason="stop"),
    ])

    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # Abstain template emitted instead of ABSTAIN text
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert len(sentence_events) == 1

    text = sentence_events[0][1]["display_text"]
    assert "ABSTAIN" not in text
    assert "搵唔到" in text  # Cantonese abstain template


@pytest.mark.asyncio
async def test_voice_turn_medical_blocked():
    """Test medical advice blocked and decline template appended."""
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=4)

    # LLM tries to give medical advice
    llm.add_round([
        TextDelta(text="你應該食呢隻藥，每日三次。"),
        Done(finish_reason="stop"),
    ])

    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # Medical sentence blocked, decline template emitted
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert len(sentence_events) == 1

    text = sentence_events[0][1]["display_text"]
    assert "醫療意見" in text  # decline_medical_advice template


@pytest.mark.asyncio
async def test_voice_turn_streaming_multiple_sentences():
    """Test streaming LLM output split into multiple sentences."""
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=5)

    # LLM streams long response incrementally
    llm.add_round([
        TextDelta(text="我哋"),
        TextDelta(text="有三間"),
        TextDelta(text="分店。"),
        TextDelta(text="中環、"),
        TextDelta(text="旺角"),
        TextDelta(text="同"),
        TextDelta(text="沙田。"),
        TextDelta(text="你想去邊間？"),
        Done(finish_reason="stop"),
    ])

    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # Should split into multiple sentences
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert len(sentence_events) >= 2

    # Verify sentence indices sequential
    for i, (_, payload) in enumerate(sentence_events):
        assert payload["index"] == i


@pytest.mark.asyncio
async def test_voice_turn_with_lexicon():
    """Test pronunciation lexicon applied during synthesis."""
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=6)

    # Setup lexicon
    @dataclass
    class MockPatient:
        def reading_aliases(self, lang: Lang) -> dict[str, str]:
            if lang == "yue":
                return {"曾美華": "增美華"}
            return {}

    lexicon = Lexicon.build(MockClinic(), MockPatient())

    # LLM mentions patient name
    llm.add_round([
        TextDelta(text="你好，曾美華。"),
        Done(finish_reason="stop"),
    ])

    speech = SpeechOutput(turn, deps, "yue")
    speech.set_lexicon(lexicon)
    worker_task = asyncio.create_task(speech.worker())

    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # Display text unchanged
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert "曾美華" in sentence_events[0][1]["display_text"]

    # TTS text substituted
    tts_text = tts.recorded_calls[0][0]
    assert "增美華" in tts_text


@pytest.mark.asyncio
async def test_voice_turn_tts_failure_recovery():
    """Test TTS failure: shows text but continues to next sentence."""

    # Failing TTS that fails twice on first sentence (exhausts retry)
    class FailOnceTTS(MockTTS):
        def __init__(self):
            super().__init__()
            self.call_count = 0

        async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
            self.call_count += 1
            # Fail on calls 1 and 2 (first sentence, both attempts)
            if self.call_count in (1, 2):
                raise Exception("Network error")
            return await super().synthesize(text, lang, voice)

    tts = FailOnceTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=7)

    # LLM generates two sentences
    llm.add_round([
        TextDelta(text="第一句。第二句。"),
        Done(finish_reason="stop"),
    ])

    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    async for event in llm.stream([], []):
        if isinstance(event, TextDelta):
            await speech.feed(event.text)

    await speech.finish()
    await worker_task

    # Both sentences shown as JSON
    sentence_events = [e for e in outbox.events if e[0] == "assistant_sentence"]
    assert len(sentence_events) == 2

    # Only second sentence has audio (first failed)
    assert len(outbox.bytes) == 1

    # Error emitted for first sentence
    assert len(outbox.errors) == 1
    assert outbox.errors[0][0] == "TTS_FAILED"


@pytest.mark.asyncio
async def test_voice_turn_language_switch():
    """Test language switch mid-turn."""
    tts = MockTTS()
    llm = ScriptedLLM()
    outbox = MockOutbox()

    deps = MockDeps(
        tts=tts,
        llm=llm,
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=outbox,
    )

    turn = MockTurn(turn_no=8)

    # Start with Cantonese
    llm.add_round([
        TextDelta(text="你好。"),
        Done(finish_reason="stop"),
    ])

    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    # Feed first part
    await speech.feed("你好。")

    # Switch to English (simulating decide_langs update)
    speech.set_reply_lang("en")

    # Feed second part
    await speech.feed("Hello.")

    await speech.finish()
    await worker_task

    # First sentence Cantonese
    assert outbox.events[0][1]["lang"] == "yue"
    assert tts.recorded_calls[0][1] == "yue"

    # Second sentence English
    assert outbox.events[1][1]["lang"] == "en"
    assert tts.recorded_calls[1][1] == "en"
