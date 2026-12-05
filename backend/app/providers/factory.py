"""Provider factory.

Creates provider instances based on configuration.
When PROVIDER_MODE=mock, returns only mock implementations.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from app.config import Settings
from app.protocol.errors import ErrorCode, ProviderError

from .base import ASRProvider, Embedder, LLMProvider, TTSProvider
from .embed_ollama import OllamaEmbedder
from .llm_deepseek import DeepSeekLLM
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

        # Real mode
        asr_provider = self.settings.asr_provider.strip().lower()
        if not asr_provider:
            raise ProviderError(
                ErrorCode.ASR_FAILED,
                "ASR_PROVIDER not configured. Set ASR_PROVIDER=azure in .env",
                retryable=False,
            )

        if asr_provider == "azure":
            from .asr_azure import AzureASR

            api_key = self.settings.azure_speech_key.strip()
            region = self.settings.azure_speech_region.strip()
            if not api_key or not region:
                raise ProviderError(
                    ErrorCode.ASR_FAILED,
                    "AZURE_SPEECH_KEY / AZURE_SPEECH_REGION 未配置",
                    retryable=False,
                )
            return AzureASR(
                api_key=api_key,
                region=region,
                endpoint=self.settings.azure_speech_endpoint,
            )

        raise ProviderError(
            ErrorCode.ASR_FAILED,
            f"Unknown ASR provider: {asr_provider}",
            retryable=False,
        )

    def create_tts(self) -> TTSProvider:
        """Create TTS provider."""
        if self.settings.provider_mode == "mock":
            return MockTTS()

        # Real mode
        tts_provider = self.settings.tts_provider.strip().lower()
        if not tts_provider:
            raise ProviderError(
                ErrorCode.TTS_FAILED,
                "TTS_PROVIDER not configured. Set TTS_PROVIDER=azure in .env",
                retryable=False,
            )

        if tts_provider == "azure":
            from .tts_azure import AzureTTS

            api_key = self.settings.azure_speech_key.strip()
            region = self.settings.azure_speech_region.strip()
            if not api_key or not region:
                raise ProviderError(
                    ErrorCode.TTS_FAILED,
                    "AZURE_SPEECH_KEY / AZURE_SPEECH_REGION 未配置",
                    retryable=False,
                )
            return AzureTTS(
                api_key=api_key,
                region=region,
                voice_yue=self.settings.tts_voice_yue,
                voice_en=self.settings.tts_voice_en,
                voice_zh=self.settings.tts_voice_zh,
            )

        raise ProviderError(
            ErrorCode.TTS_FAILED,
            f"Unknown TTS provider: {tts_provider}",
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

        # Real mode
        llm_provider = self.settings.llm_provider.strip().lower()
        if not llm_provider:
            raise ProviderError(
                ErrorCode.LLM_FAILED,
                "LLM_PROVIDER not configured. Set LLM_PROVIDER=deepseek in .env",
                retryable=False,
            )

        if llm_provider == "deepseek":
            api_key = self.settings.deepseek_api_key.strip()
            if not api_key:
                raise ProviderError(
                    ErrorCode.LLM_FAILED,
                    "DEEPSEEK_API_KEY is not set",
                    retryable=False,
                )
            return DeepSeekLLM(
                api_key=api_key,
                base_url=self.settings.deepseek_base_url.strip() or "https://api.deepseek.com",
                model=self.settings.deepseek_model.strip() or "deepseek-flash",
            )

        raise ProviderError(
            ErrorCode.LLM_FAILED,
            f"Unknown LLM provider: {llm_provider}",
            retryable=False,
        )

    def create_embedder(self) -> Embedder:
        """Create embedder."""
        if self.settings.provider_mode == "mock":
            return HashEmbedder()

        # Real mode
        embed_provider = self.settings.embed_provider.strip().lower()
        if not embed_provider:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                "EMBED_PROVIDER not configured. Set EMBED_PROVIDER=ollama in .env",
                retryable=False,
            )

        if embed_provider == "ollama":
            return OllamaEmbedder(
                host=self.settings.ollama_host.strip() or "http://localhost:11434",
                model=self.settings.embed_model.strip() or "bge-m3",
            )

        raise ProviderError(
            ErrorCode.EMBED_FAILED,
            f"Unknown embedder provider: {embed_provider}",
            retryable=False,
        )
