"""Mock provider implementations for testing.

All mocks record inputs for assertion and return deterministic outputs.
"""
from __future__ import annotations

import wave
from io import BytesIO
from typing import AsyncIterator

import numpy as np

from app.protocol.errors import ProviderError
from app.protocol.events import Lang

from .base import (
    AsrLangSpec,
    AsrResult,
    Done,
    LLMEvent,
    Message,
    TextDelta,
    ToolCall,
    ToolCallsReady,
    ToolSpec,
    Usage,
)

# ====================
# MockASR
# ====================


class MockASR:
    """Mock ASR that returns scripted text or falls back to MOCK_ASR_TEXT.

    Records spec and hints for assertion.
    """

    name: str = "mock_asr"
    supports_auto_lang: bool = True
    supports_hints: bool = True

    def __init__(self, default_text: str = "你好"):
        self.default_text = default_text
        self.queue: list[str] = []
        self.recorded_specs: list[AsrLangSpec] = []
        self.recorded_hints: list[list[str]] = []

    def enqueue(self, text: str) -> None:
        """Enqueue text for next transcription."""
        self.queue.append(text)

    async def transcribe(
        self, wav: bytes, spec: AsrLangSpec, hints: list[str]
    ) -> AsrResult:
        """Return next queued text or default."""
        self.recorded_specs.append(spec)
        self.recorded_hints.append(hints)

        if self.queue:
            text = self.queue.pop(0)
        else:
            text = self.default_text

        # Infer lang from spec.mode if not auto
        lang: Lang | None = None
        if spec.mode in ("yue", "en", "zh"):
            lang = spec.mode

        return AsrResult(text=text, lang=lang, confidence=0.95, provider_ms=100)


# ====================
# MockTTS
# ====================


class MockTTS:
    """Mock TTS that returns 100ms silent WAV.

    Records all synthesize calls.
    """

    name: str = "mock_tts"
    audio_mime: str = "audio/wav"

    def __init__(self):
        self.recorded_calls: list[tuple[str, Lang, str]] = []

    async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
        """Return 100ms silent WAV."""
        self.recorded_calls.append((text, lang, voice))

        # Create 100ms silent WAV at 16kHz mono
        sample_rate = 16000
        duration_s = 0.1
        num_samples = int(sample_rate * duration_s)
        silence = np.zeros(num_samples, dtype=np.int16)

        buf = BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)  # 16-bit
            wav.setframerate(sample_rate)
            wav.writeframes(silence.tobytes())

        return buf.getvalue()


# ====================
# ScriptedLLM
# ====================


class ScriptedLLM:
    """Mock LLM that plays back scripted events.

    Records tool names from each round.
    """

    name: str = "scripted_llm"

    def __init__(self):
        self.script: list[list[LLMEvent]] = []
        self.current_round = 0
        self.recorded_tool_names: list[list[str]] = []

    def add_round(self, events: list[LLMEvent]) -> None:
        """Add a scripted round."""
        self.script.append(events)

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
    ) -> AsyncIterator[LLMEvent]:
        """Stream scripted events for current round."""
        # Record tool names
        tool_names = [t.name for t in tools]
        self.recorded_tool_names.append(tool_names)

        if self.current_round >= len(self.script):
            raise ProviderError("LLM_FAILED", "No more scripted rounds", retryable=False)

        events = self.script[self.current_round]
        self.current_round += 1

        for event in events:
            yield event

    async def complete_json(
        self,
        messages: list[Message],
        schema: dict,
        *,
        max_tokens: int = 100,
    ) -> dict:
        """Return empty dict (router fallback not commonly tested)."""
        return {"skill": "clinic_faq"}


# ====================
# DemoMockLLM
# ====================


class DemoMockLLM:
    """Mock LLM for demo when keys not configured.

    Stateless per round: when the round follows tool results it
    acknowledges them; otherwise it picks a tool by keyword or answers
    with fixed text. (A previous process-global round counter made every
    turn after the first reply "Got it." regardless of input.)
    """

    name: str = "demo_mock_llm"

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
    ) -> AsyncIterator[LLMEvent]:
        """Generate demo responses."""
        # After-tool round: generic acknowledgment.
        if any(m.role == "tool" for m in messages):
            yield TextDelta(text="Got it. ")
            yield TextDelta(text="Is there anything else?")
            yield Usage(prompt_tokens=100, completion_tokens=8)
            yield Done(finish_reason="stop")
            return

        # Get user text from last user message
        user_msg = next((m for m in reversed(messages) if m.role == "user"), None)
        user_text = (user_msg.content if user_msg else "").lower()

        tool_map = {t.name: t for t in tools}

        # Pick a tool based on keywords
        if "search" in user_text or "知识" in user_text or "knowledge" in user_text:
            if "search_knowledge" in tool_map:
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_1",
                            name="search_knowledge",
                            arguments={"query": "demo query"},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return
        elif "find" in user_text or "available" in user_text or "slots" in user_text:
            if "find_available_slots" in tool_map:
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_1",
                            name="find_available_slots",
                            arguments={"branch": "central"},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

        # No tool, just text
        yield TextDelta(text="I can help you with that. ")
        yield TextDelta(text="Please let me know what you need.")
        yield Usage(prompt_tokens=50, completion_tokens=10)
        yield Done(finish_reason="stop")

    async def complete_json(
        self,
        messages: list[Message],
        schema: dict,
        *,
        max_tokens: int = 100,
    ) -> dict:
        """Return fallback skill."""
        return {"skill": "clinic_faq"}


# ====================
# HashEmbedder
# ====================


class HashEmbedder:
    """Deterministic embedder using character 2-grams.

    Hashes 2-grams to 256 dimensions with L2 normalization.
    """

    name: str = "hash_embedder"
    dim: int = 256

    def embed_batch_sync(self, texts: list[str]) -> np.ndarray:
        """Synchronous embedding core (pure CPU, no I/O)."""
        embeddings = []

        for text in texts:
            vec = np.zeros(self.dim, dtype=np.float32)
            # Generate character 2-grams
            for i in range(len(text) - 1):
                bigram = text[i : i + 2]
                # Hash to dimension
                h = hash(bigram) % self.dim
                vec[h] += 1.0

            # L2 normalize
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm

            embeddings.append(vec)

        return np.array(embeddings, dtype=np.float32)

    async def embed(self, texts: list[str]) -> np.ndarray:
        """Embed texts using 2-gram hashing."""
        return self.embed_batch_sync(texts)
