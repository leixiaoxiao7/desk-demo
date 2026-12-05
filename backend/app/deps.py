"""Dependency injection for singletons.

Creates provider instances via factory based on settings.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import settings
from app.providers import ASRProvider, Embedder, LLMProvider, TTSProvider
from app.providers.factory import ProviderFactory


@dataclass
class Deps:
    """Singleton dependencies container."""

    asr: ASRProvider
    tts: TTSProvider
    llm: LLMProvider
    embedder: Embedder


# Singleton factory
_factory = ProviderFactory(settings)

# Singleton instances (created on import in mock mode)
# In real mode, creation will be deferred or will raise ProviderError
_deps: Deps | None = None


def get_deps() -> Deps:
    """Get singleton dependencies.

    Creates singletons on first call.
    """
    global _deps
    if _deps is None:
        _deps = Deps(
            asr=_factory.create_asr(),
            tts=_factory.create_tts(),
            llm=_factory.create_llm(),
            embedder=_factory.create_embedder(),
        )
    return _deps
