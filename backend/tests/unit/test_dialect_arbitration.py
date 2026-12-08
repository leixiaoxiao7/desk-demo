"""Mandarin/Cantonese arbitration for ambiguous Chinese clips."""
from __future__ import annotations

import asyncio

import pytest

from app.protocol.errors import ErrorCode, ProviderError
from app.providers.base import AsrResult
from app.voice import dialect
from app.voice.dialect import arbitrate_dialect, needs_dialect_check


class FixedLocaleASR:
    """Returns a scripted (text, confidence) per fixed dialect."""

    def __init__(self, by_lang: dict, delay_s: float = 0.0):
        self.by_lang = by_lang
        self.delay_s = delay_s
        self.specs = []

    async def transcribe(self, wav, spec, hints):
        self.specs.append(spec)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        outcome = self.by_lang[spec.lang]
        if isinstance(outcome, Exception):
            raise outcome
        text, confidence = outcome
        return AsrResult(text=text, lang=spec.lang, confidence=confidence, provider_ms=10)


def _first(text="你好，你還聽到我嗎？", lang="yue"):
    return AsrResult(text=text, lang=lang, confidence=0.8, provider_ms=100)


class TestNeedsDialectCheck:
    def test_cantonese_label_without_markers(self):
        assert needs_dialect_check("yue", "你好，你還聽到我嗎？", None)
        assert needs_dialect_check("yue", "你好。", "yue")

    def test_cantonese_markers_settle_it(self):
        assert not needs_dialect_check("yue", "我想睇醫生呀", None)

    def test_mandarin_words_settle_it(self):
        # correct_asr_lang already flips these to Mandarin.
        assert not needs_dialect_check("yue", "你能用普通話回答我嗎？", None)

    def test_mandarin_label_only_checked_inside_cantonese_call(self):
        assert not needs_dialect_check("zh", "我想预约医生", None)
        assert not needs_dialect_check("zh", "我想预约医生", "zh")
        assert needs_dialect_check("zh", "我想预约医生", "yue")
        assert not needs_dialect_check("zh", "你知道我在说什么吗", "yue")

    def test_non_chinese_never_checked(self):
        assert not needs_dialect_check("en", "hello", None)
        assert not needs_dialect_check("yue", "Hello can you hear me", None)
        assert not needs_dialect_check(None, "你好", None)


@pytest.mark.asyncio
async def test_mandarin_wins_and_uses_zh_cn_text():
    asr = FixedLocaleASR({"yue": ("你好，你還聽到我嗎？", 0.62), "zh": ("你好，你还听得到我吗？", 0.91)})
    result, info = await arbitrate_dialect(asr, b"wav", [], _first())
    assert result.lang == "zh"
    assert result.text == "你好，你还听得到我吗？"
    assert info == {"yue": 0.62, "zh": 0.91, "winner": "zh"}
    assert sorted(s.lang for s in asr.specs) == ["yue", "zh"]
    assert all(s.mode == "fixed" for s in asr.specs)


@pytest.mark.asyncio
async def test_cantonese_wins_keeps_original_result():
    first = _first("我想約醫生", "yue")
    asr = FixedLocaleASR({"yue": ("我想約醫生", 0.9), "zh": ("我想要医生", 0.5)})
    result, info = await arbitrate_dialect(asr, b"wav", [], first)
    assert result is first
    assert info["winner"] == "yue"


@pytest.mark.asyncio
async def test_mandarin_label_overturned_to_cantonese():
    first = _first("我想约医生", "zh")
    asr = FixedLocaleASR({"yue": ("我想約醫生", 0.88), "zh": ("我想约医生", 0.55)})
    result, _ = await arbitrate_dialect(asr, b"wav", [], first)
    assert (result.lang, result.text) == ("yue", "我想約醫生")


@pytest.mark.asyncio
async def test_tie_within_margin_keeps_label():
    first = _first()
    lead = dialect.DIALECT_MARGIN / 2
    asr = FixedLocaleASR({"yue": ("你好", 0.80), "zh": ("你好", 0.80 + lead)})
    result, info = await arbitrate_dialect(asr, b"wav", [], first)
    assert result is first
    assert info["winner"] is None


@pytest.mark.asyncio
async def test_provider_error_falls_back_to_other_or_original():
    first = _first()
    err = ProviderError(ErrorCode.ASR_FAILED, "boom", retryable=True)
    asr = FixedLocaleASR({"yue": err, "zh": err})
    result, info = await arbitrate_dialect(asr, b"wav", [], first)
    assert result is first
    assert info["winner"] is None


@pytest.mark.asyncio
async def test_timeout_keeps_original(monkeypatch):
    monkeypatch.setattr(dialect, "DIALECT_TIMEOUT_S", 0.01)
    first = _first()
    asr = FixedLocaleASR({"yue": ("你好", 0.5), "zh": ("你好", 0.9)}, delay_s=0.5)
    result, info = await arbitrate_dialect(asr, b"wav", [], first)
    assert result is first
    assert info == {"winner": None, "error": "timeout"}
