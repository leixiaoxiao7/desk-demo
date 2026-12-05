"""Provider factory.

Creates provider instances based on configuration.
When PROVIDER_MODE=mock, returns only mock implementations.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from app.config import Settings
from app.protocol.errors import ErrorCode, ProviderError

from .base import ASRProvider, Embedder, LLMProvider, TTSProvider
from .mock import DemoMockLLM, HashEmbedder, MockASR, MockTTS, ScriptedLLM

if TYPE_CHECKING:
    pass


class ProviderFactory:
    """Factory for creating provider instances."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def create_asr(self) -> ASRProvider:
        """Create ASR provider."""
        if self.settings.provider_mode == "mock":
            # Read MOCK_ASR_TEXT from env if available
            default_text = getattr(self.settings, "mock_asr_text", "你好")
            return MockASR(default_text=default_text)

        # Real providers will be implemented in T20
        raise ProviderError(
            ErrorCode.INTERNAL,
            "Real ASR providers not yet implemented",
            retryable=False,
        )

    def create_tts(self) -> TTSProvider:
        """Create TTS provider."""
        if self.settings.provider_mode == "mock":
            return MockTTS()

        # Real providers will be implemented in T20
        raise ProviderError(
            ErrorCode.INTERNAL,
            "Real TTS providers not yet implemented",
            retryable=False,
        )

    def create_llm(self, *, for_demo: bool = False) -> LLMProvider:
        """Create LLM provider.

        Args:
            for_demo: If True and in mock mode, return DemoMockLLM instead of ScriptedLLM
        """
        if self.settings.provider_mode == "mock":
            if for_demo:
                return DemoMockLLM()
            else:
                return ScriptedLLM()

        # Real providers will be implemented in T20
        raise ProviderError(
            ErrorCode.INTERNAL,
            "Real LLM providers not yet implemented",
            retryable=False,
        )

    def create_embedder(self) -> Embedder:
        """Create embedder."""
        if self.settings.provider_mode == "mock":
            return HashEmbedder()

        # Real providers will be implemented in T20
        raise ProviderError(
            ErrorCode.INTERNAL,
            "Real embedders not yet implemented",
            retryable=False,
        )
