"""ASR language selection logic.

Determines which language to use for ASR based on user mode, profile, and session state.
See TECH_PLAN §6.3.
"""
from __future__ import annotations

from app.protocol.events import Lang, LangMode
from app.providers.base import AsrLangSpec


def choose_asr_lang(
    lang_mode: LangMode,
    lang_pref: Lang | None,
    last_user_lang: Lang | None,
    supports_auto: bool,
) -> AsrLangSpec:
    """Choose ASR language mode and parameters.

    Args:
        lang_mode: User's language mode selection from UI
        lang_pref: Confirmed profile language preference (None if not identified)
        last_user_lang: Detected language from previous turn (None on first turn)
        supports_auto: Whether ASR provider supports auto language detection

    Returns:
        AsrLangSpec with mode and language parameters

    Algorithm per §6.3:
    - If user selected a specific language, use it (fixed mode)
    - If auto and provider supports it, use auto mode with candidates
    - Otherwise use fixed mode with prior language as fallback
    """
    # User explicitly selected a language
    if lang_mode != "auto":
        return AsrLangSpec(mode="fixed", lang=lang_mode)

    # Determine prior language: last turn > profile preference > default yue
    prior = last_user_lang or lang_pref or "yue"

    # Provider supports auto detection
    if supports_auto:
        return AsrLangSpec(
            mode="auto",
            lang=None,
            candidates=("yue", "en", "zh"),
            prior=prior,
        )

    # Fallback: fixed mode with prior language
    return AsrLangSpec(mode="fixed", lang=prior, prior=prior)
