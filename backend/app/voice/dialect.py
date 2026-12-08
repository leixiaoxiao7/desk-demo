"""Acoustic Mandarin/Cantonese arbitration for ambiguous Chinese clips.

Azure's auto language ID labels most Mandarin speech as zh-HK, and the
zh-HK recognizer writes it in Traditional characters. When the transcript
carries no dialect-specific words, the text cannot settle the dialect, so
the clip is re-recognized with both fixed locales and the more confident
recognizer wins.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.protocol.events import Lang
from app.providers.base import AsrLangSpec, AsrResult
from app.voice.language import ZH_WORDS, has_yue_evidence, has_zh_evidence

logger = logging.getLogger(__name__)

# Minimum confidence lead (0-1 scale) before the other dialect replaces the
# recognizer's label. On synthetic voices the two scores overlap on neutral
# sentences (docs/spike_results.md), so this rarely overturns a label; the
# trace's dialect_check scores are kept for calibration on real callers.
DIALECT_MARGIN = 0.05
DIALECT_TIMEOUT_S = 3.0


def _has_cjk(text: str) -> bool:
    return any("一" <= c <= "鿿" for c in text)


def needs_dialect_check(asr_lang: Lang | None, text: str, prior: Lang | None) -> bool:
    """True when a Chinese clip's dialect label has no support in the text.

    - Labelled Cantonese with neither Cantonese nor Mandarin evidence
      (Mandarin evidence already flips it in correct_asr_lang).
    - Labelled Mandarin inside a Cantonese conversation with no Cantonese
      markers and no Mandarin grammar words. Simplified script is not
      evidence here: the zh-CN recognizer writes everything in Simplified.
    """
    if asr_lang not in ("yue", "zh") or not text or not _has_cjk(text):
        return False
    if has_yue_evidence(text):
        return False
    if asr_lang == "yue":
        return not has_zh_evidence(text)
    return prior == "yue" and not any(w in text for w in ZH_WORDS)


async def _fixed(asr: Any, wav: bytes, lang: Lang, hints: list[str]) -> AsrResult:
    return await asr.transcribe(wav, AsrLangSpec(mode="fixed", lang=lang), hints)


def _score(result: AsrResult | BaseException) -> float:
    if isinstance(result, BaseException) or not result.text.strip():
        return 0.0
    return result.confidence if result.confidence is not None else 0.0


async def arbitrate_dialect(
    asr: Any, wav: bytes, hints: list[str], first: AsrResult
) -> tuple[AsrResult, dict[str, Any]]:
    """Re-recognize with zh-HK and zh-CN; return the chosen result and scores.

    Keeps ``first`` unless the other dialect leads by more than
    DIALECT_MARGIN. Any provider error or timeout keeps ``first``.
    """
    try:
        yue_res, zh_res = await asyncio.wait_for(
            asyncio.gather(
                _fixed(asr, wav, "yue", hints),
                _fixed(asr, wav, "zh", hints),
                return_exceptions=True,
            ),
            timeout=DIALECT_TIMEOUT_S,
        )
    except asyncio.TimeoutError:
        logger.info("Dialect check timed out; keeping %s", first.lang)
        return first, {"winner": None, "error": "timeout"}

    yue_score, zh_score = _score(yue_res), _score(zh_res)
    info: dict[str, Any] = {"yue": round(yue_score, 3), "zh": round(zh_score, 3)}
    if yue_score == 0.0 and zh_score == 0.0:
        info["winner"] = None
        return first, info

    winner: Lang | None = None
    if zh_score - yue_score > DIALECT_MARGIN:
        winner = "zh"
    elif yue_score - zh_score > DIALECT_MARGIN:
        winner = "yue"
    info["winner"] = winner

    if winner is None or winner == first.lang:
        return first, info
    chosen = zh_res if winner == "zh" else yue_res
    if not isinstance(chosen, AsrResult):
        return first, info
    return (
        AsrResult(
            text=chosen.text,
            lang=winner,
            confidence=chosen.confidence,
            provider_ms=first.provider_ms + chosen.provider_ms,
        ),
        info,
    )
