"""Unit tests for SpeechOutput class.

Tests sentence splitting, gates, lexicon, TTS queueing, and worker.
Uses MockTTS (100ms silent WAV, no network).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.protocol import frames
from app.protocol.events import Lang
from app.providers.mock import MockTTS
from app.voice.lexicon import Lexicon
from app.voice.speech import SpeechOutput


# ====================
# Test Fixtures
# ====================


@dataclass
class MockSettings:
    """Mock settings with TTS voices."""

    tts_voice_yue: str = "yue-voice"
    tts_voice_en: str = "en-voice"
    tts_voice_zh: str = "zh-voice"
    enable_filler: bool = False  # Disable filler for unit tests
    continuous_mode: bool = False
    asr_min_confidence: float = 0.5


@dataclass
class MockClinic:
    """Mock clinic for lexicon."""

    def tts_aliases(self, lang: Lang) -> dict[str, str]:
        return {}


@dataclass
class MockPatient:
    """Mock patient context."""

    def reading_aliases(self, lang: Lang) -> dict[str, str]:
        if lang == "yue":
            return {"曾美華": "增美華"}
        return {}


class MockOutbox:
    """Mock outbox that records emitted events and bytes."""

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
    settings: MockSettings
    clinic: MockClinic
    outbox: MockOutbox


@dataclass
class MockTurn:
    """Mock turn context."""

    turn_no: int
    abstain_triggered: bool = False
    timings: dict[str, float] = field(default_factory=dict)


@pytest.fixture
def deps():
    """Create mock dependencies."""
    # Clear presynthesis cache to ensure test isolation
    from app.voice.speech import PRESYNTH_CACHE
    PRESYNTH_CACHE.clear()

    return MockDeps(
        tts=MockTTS(),
        settings=MockSettings(),
        clinic=MockClinic(),
        outbox=MockOutbox(),
    )


@pytest.fixture
def turn():
    """Create mock turn."""
    return MockTurn(turn_no=1)


# ====================
# Test Cases
# ====================


@pytest.mark.asyncio
async def test_feed_single_sentence(deps, turn):
    """Test feeding single complete sentence."""
    speech = SpeechOutput(turn, deps, "yue")

    # Start worker
    worker_task = asyncio.create_task(speech.worker())

    # Feed sentence
    await speech.feed("你好，我係助手。")
    await speech.finish()

    await worker_task

    # Check events
    assert len(deps.outbox.events) == 1
    event_type, payload = deps.outbox.events[0]
    assert event_type == "assistant_sentence"
    assert payload["index"] == 0
    assert payload["display_text"] == "你好，我係助手。"
    assert payload["lang"] == "yue"

    # Check audio frame
    assert len(deps.outbox.bytes) == 1
    kind, flags, turn_no, seq, payload = frames.unpack_frame(deps.outbox.bytes[0])
    assert kind == frames.KIND_SERVER_AUDIO
    assert turn_no == 1
    assert seq == 0
    assert flags == frames.FLAG_LAST_CHUNK

    # Check TTS called
    assert len(deps.tts.recorded_calls) == 1
    text, lang, voice = deps.tts.recorded_calls[0]
    assert text == "你好，我係助手。"
    assert lang == "yue"
    assert voice == "yue-voice"


@pytest.mark.asyncio
async def test_feed_multiple_sentences(deps, turn):
    """Test feeding multiple sentences."""
    speech = SpeechOutput(turn, deps, "en")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("Hello. How can I help? Just ask.")
    await speech.finish()

    await worker_task

    # Should have 3 sentences
    assert len(deps.outbox.events) == 3
    assert deps.outbox.events[0][1]["display_text"] == "Hello."
    assert deps.outbox.events[1][1]["display_text"] == "How can I help?"
    assert deps.outbox.events[2][1]["display_text"] == "Just ask."

    # Check audio frames
    assert len(deps.outbox.bytes) == 3

    # Check TTS calls
    assert len(deps.tts.recorded_calls) == 3


@pytest.mark.asyncio
async def test_feed_incremental(deps, turn):
    """Test feeding text incrementally (streaming LLM)."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("你好")
    await speech.feed("，")
    await speech.feed("我係")
    await speech.feed("助手。")
    await speech.feed("有咩可以")
    await speech.feed("幫你？")
    await speech.finish()

    await worker_task

    # Should split into 2 sentences
    assert len(deps.outbox.events) == 2
    assert "你好，我係助手。" in deps.outbox.events[0][1]["display_text"]
    assert "有咩可以幫你？" in deps.outbox.events[1][1]["display_text"]


@pytest.mark.asyncio
async def test_say_template(deps, turn):
    """Test rendering and saying template."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.say_template("greeting")
    await speech.finish()

    await worker_task

    # Check events: template_played first, then assistant_sentence
    assert len(deps.outbox.events) == 2
    assert deps.outbox.events[0] == ("template_played", {"key": "greeting"})
    text = deps.outbox.events[1][1]["display_text"]
    assert "你好" in text
    assert "示範醫療集團" in text

    # Check TTS
    assert len(deps.tts.recorded_calls) == 1


@pytest.mark.asyncio
async def test_set_reply_lang(deps, turn):
    """Test updating reply language."""
    speech = SpeechOutput(turn, deps, "yue")
    assert speech.reply_lang == "yue"
    assert speech.voice == "yue-voice"

    speech.set_reply_lang("en")
    assert speech.reply_lang == "en"
    assert speech.voice == "en-voice"


@pytest.mark.asyncio
async def test_lexicon_substitution(deps, turn):
    """Test lexicon pronunciation substitution."""
    speech = SpeechOutput(turn, deps, "yue")
    lexicon = Lexicon.build(MockClinic(), MockPatient())
    speech.set_lexicon(lexicon)

    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("你好，曾美華。")
    await speech.finish()

    await worker_task

    # Display text unchanged
    assert deps.outbox.events[0][1]["display_text"] == "你好，曾美華。"

    # Spoken text substituted
    tts_text = deps.tts.recorded_calls[0][0]
    assert "增美華" in tts_text


@pytest.mark.asyncio
async def test_citation_markers_stripped(deps, turn):
    """Test citation markers [S1] [M2] [P3] stripped for TTS."""
    speech = SpeechOutput(turn, deps, "yue")
    speech.add_citation("S1")
    speech.add_citation("M2")

    worker_task = asyncio.create_task(speech.worker())

    # Feed sentence with inline citations (before punctuation)
    await speech.feed("診所喺中環[S1]，你之前嚟過[M2]。")
    await speech.finish()

    await worker_task

    # Display keeps markers
    display = deps.outbox.events[0][1]["display_text"]
    assert "[S1]" in display
    assert "[M2]" in display

    # Spoken strips markers
    tts_text = deps.tts.recorded_calls[0][0]
    assert "[S1]" not in tts_text
    assert "[M2]" not in tts_text
    assert "診所喺中環" in tts_text


@pytest.mark.asyncio
async def test_gate_abstain(deps, turn):
    """Test ABSTAIN gate: replaces turn output with abstain template."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    # First sentence starts with ABSTAIN
    await speech.feed("ABSTAIN")
    await speech.finish()

    await worker_task

    # Should emit abstain template, not ABSTAIN text
    assert len(deps.outbox.events) == 2
    assert deps.outbox.events[0] == ("template_played", {"key": "abstain"})
    text = deps.outbox.events[1][1]["display_text"]
    assert "ABSTAIN" not in text
    assert "搵唔到" in text or "找不到" in text or "can't find" in text.lower()


@pytest.mark.asyncio
async def test_gate_invalid_citation(deps, turn):
    """Test invalid citation gate: sentence blocked."""
    speech = SpeechOutput(turn, deps, "yue")
    # Only S1 issued
    speech.add_citation("S1")

    worker_task = asyncio.create_task(speech.worker())

    # Reference S2 not issued (inline with text so it's in same sentence)
    await speech.feed("診所喺中環[S2]。")
    await speech.finish()

    await worker_task

    # Sentence blocked, no events
    assert len(deps.outbox.events) == 0
    assert len(deps.tts.recorded_calls) == 0


@pytest.mark.asyncio
async def test_gate_overreach_claim(deps, turn):
    """Test overreach gate: blocks claiming action done."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("已經幫你預約咗。")
    await speech.finish()

    await worker_task

    # Blocked
    assert len(deps.outbox.events) == 0


@pytest.mark.asyncio
async def test_gate_medical_advice(deps, turn):
    """Test medical advice gate: blocks sentence and appends decline template."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("你應該食呢隻藥。")
    await speech.finish()

    await worker_task

    # Blocked sentence not shown, but decline_medical_advice template emitted
    assert len(deps.outbox.events) == 2
    assert deps.outbox.events[0] == ("template_played", {"key": "decline_medical_advice"})
    text = deps.outbox.events[1][1]["display_text"]
    assert "醫療意見" in text or "medical advice" in text.lower()


@pytest.mark.asyncio
async def test_speaking_state_transition(deps, turn):
    """Test state transitions from thinking to speaking."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    # Initially no speaking state
    assert len(deps.outbox.states) == 0

    await speech.feed("你好。")
    await speech.finish()

    await worker_task

    # After first audio, speaking state emitted
    assert "speaking" in deps.outbox.states


@pytest.mark.asyncio
async def test_tts_failure_continues(deps, turn):
    """Test TTS failure: emits error but continues to next sentence."""

    # Create TTS that fails twice on second call (exhausts retries)
    class FailingTTS(MockTTS):
        def __init__(self):
            super().__init__()
            self.call_count = 0

        async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
            self.call_count += 1
            # Fail on calls 2 and 3 (second sentence, both attempts)
            if self.call_count in (2, 3):
                raise Exception("TTS service down")
            return await super().synthesize(text, lang, voice)

    deps.tts = FailingTTS()
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("第一句。第二句。第三句。")
    await speech.finish()

    await worker_task

    # All 3 sentences emitted as JSON
    assert len(deps.outbox.events) == 3

    # Only 2 audio frames (second failed)
    assert len(deps.outbox.bytes) == 2

    # Error emitted for second sentence
    assert len(deps.outbox.errors) == 1
    code, message, context = deps.outbox.errors[0]
    assert code == "TTS_FAILED"
    assert context["index"] == 1


@pytest.mark.asyncio
async def test_finish_flushes_incomplete_sentence(deps, turn):
    """Test finish() emits incomplete sentence from splitter."""
    speech = SpeechOutput(turn, deps, "en")
    worker_task = asyncio.create_task(speech.worker())

    # Feed text without sentence ender
    await speech.feed("Hello, how are you")
    await speech.finish()

    await worker_task

    # Incomplete sentence flushed
    assert len(deps.outbox.events) == 1
    assert deps.outbox.events[0][1]["display_text"] == "Hello, how are you"


@pytest.mark.asyncio
async def test_multiple_languages(deps, turn):
    """Test switching languages."""
    speech = SpeechOutput(turn, deps, "yue")

    # Start with Cantonese
    worker_task = asyncio.create_task(speech.worker())
    await speech.feed("你好。")

    # Switch to English
    speech.set_reply_lang("en")
    await speech.feed("Hello.")

    await speech.finish()
    await worker_task

    # First sentence Cantonese
    assert deps.outbox.events[0][1]["lang"] == "yue"
    assert deps.tts.recorded_calls[0][1] == "yue"

    # Second sentence English
    assert deps.outbox.events[1][1]["lang"] == "en"
    assert deps.tts.recorded_calls[1][1] == "en"


@pytest.mark.asyncio
async def test_source_labels_extraction(deps, turn):
    """Test extraction of source labels from display text."""
    speech = SpeechOutput(turn, deps, "yue")
    speech.add_citation("S1")
    speech.add_citation("M2")
    speech.add_citation("P3")

    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("診所喺中環[S1]，你叫曾美華[P3]，你鍾意下晝[M2]。")
    await speech.finish()

    await worker_task

    # Source labels extracted
    source_labels = deps.outbox.events[0][1]["source_labels"]
    assert source_labels == ["S1", "P3", "M2"]


@pytest.mark.asyncio
async def test_cancel_during_synthesis(deps, turn):
    """Test cancellation (barge-in) stops worker cleanly."""

    # Create slow TTS
    class SlowTTS(MockTTS):
        async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
            await asyncio.sleep(10)  # Very slow
            return await super().synthesize(text, lang, voice)

    deps.tts = SlowTTS()
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("第一句。")
    # Don't wait for finish

    # Cancel after a short delay
    await asyncio.sleep(0.1)
    worker_task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await worker_task


@pytest.mark.asyncio
async def test_sender_type_ai_default(deps, turn):
    """AI messages are emitted with sender_type='ai'."""
    speech = SpeechOutput(turn, deps, "yue")
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("你好，我係助手。")
    await speech.finish()
    await worker_task

    event_type, payload = deps.outbox.events[0]
    assert event_type == "assistant_sentence"
    assert payload["sender_type"] == "ai"
    # TTS audio was produced
    assert len(deps.outbox.bytes) > 0


@pytest.mark.asyncio
async def test_sender_type_human_takeover(deps, turn):
    """Human receptionist messages are emitted with sender_type='human' and still synthesize TTS audio."""
    speech = SpeechOutput(turn, deps, "yue", human_takeover=True)
    worker_task = asyncio.create_task(speech.worker())

    await speech.feed("抱歉這週聖誕假期，無法預約了。")
    await speech.finish()
    await worker_task

    event_type, payload = deps.outbox.events[0]
    assert event_type == "assistant_sentence"
    assert payload["sender_type"] == "human"
    assert payload["display_text"] == "抱歉這週聖誕假期，無法預約了。"
    # Human message is also spoken: audio bytes were synthesized and sent
    assert len(deps.outbox.bytes) > 0
