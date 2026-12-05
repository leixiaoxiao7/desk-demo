"""Provider protocol definitions.

All provider types (ASR, TTS, LLM, Embedder) are defined as Protocol classes.
Mock and real implementations conform to these protocols.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, AsyncIterator, Literal, Protocol

import numpy as np
from pydantic import BaseModel

from app.protocol.events import Lang

# ====================
# LLM Provider
# ====================


class ToolCall(BaseModel):
    """Represents a tool call from the LLM."""

    id: str
    name: str
    arguments: dict[str, Any] = {}
    raw_arguments: str | None = None  # JSON parsing failed; preserve original


class Message(BaseModel):
    """Chat message in LLM conversation."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] = []
    tool_call_id: str | None = None
    name: str | None = None


@dataclass
class TextDelta:
    """LLM streaming event: incremental text."""

    text: str


@dataclass
class ToolCallsReady:
    """LLM streaming event: tool calls available."""

    calls: list[ToolCall]


@dataclass
class Usage:
    """LLM streaming event: token usage."""

    prompt_tokens: int
    completion_tokens: int


@dataclass
class Done:
    """LLM streaming event: generation finished."""

    finish_reason: str


LLMEvent = TextDelta | ToolCallsReady | Usage | Done


class ToolSpec(BaseModel):
    """Tool definition for LLM."""

    name: str
    description: str
    parameters: dict  # JSON schema from model_json_schema()


class LLMProvider(Protocol):
    """LLM provider protocol."""

    name: str

    def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
    ) -> AsyncIterator[LLMEvent]:
        """Stream LLM generation with optional tool calling."""
        ...

    async def complete_json(
        self,
        messages: list[Message],
        schema: dict,
        *,
        max_tokens: int = 100,
    ) -> dict:
        """Generate JSON response conforming to schema (for router fallback)."""
        ...


# ====================
# ASR Provider
# ====================


@dataclass(frozen=True)
class AsrLangSpec:
    """Language specification for ASR.

    Fields defined in TECH_PLAN §6.3.

    mode: "fixed" uses a single language; "auto" lets ASR detect from candidates.
    lang: Language code when mode="fixed" (None for auto mode).
    candidates: Tuple of languages when mode="auto" (empty for fixed mode).
    prior: Prior language hint (for trace/debugging only).
    """

    mode: Literal["fixed", "auto"]
    lang: Lang | None = None  # Used when mode="fixed"
    candidates: tuple[Lang, ...] = ()  # Used when mode="auto"
    prior: Lang | None = None  # For trace only


class AsrResult(BaseModel):
    """ASR transcription result."""

    text: str
    lang: Lang | None = None
    confidence: float | None = None
    provider_ms: int


class ASRProvider(Protocol):
    """ASR provider protocol."""

    name: str
    supports_auto_lang: bool
    supports_hints: bool

    async def transcribe(
        self, wav: bytes, spec: AsrLangSpec, hints: list[str]
    ) -> AsrResult:
        """Transcribe audio (WAV format) with optional hints."""
        ...


# ====================
# TTS Provider
# ====================


class TTSProvider(Protocol):
    """TTS provider protocol."""

    name: str
    audio_mime: str  # "audio/mpeg" or "audio/wav"

    async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
        """Synthesize speech from text."""
        ...


# ====================
# Embedder
# ====================


class Embedder(Protocol):
    """Text embedding provider protocol."""

    name: str
    dim: int

    async def embed(self, texts: list[str]) -> np.ndarray:
        """Embed texts to vectors (float32, L2-normalized)."""
        ...
