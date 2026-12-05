"""Tests for ASR language selection."""
import pytest

from app.voice.asr_lang import AsrLangSpec, choose_asr_lang


class TestChooseAsrLang:
    """Test ASR language mode selection."""

    def test_explicit_language_selected(self):
        """User selected specific language → fixed mode."""
        spec = choose_asr_lang("yue", None, None, True)
        assert spec.mode == "fixed"
        assert spec.lang == "yue"

        spec = choose_asr_lang("en", None, None, False)
        assert spec.mode == "fixed"
        assert spec.lang == "en"

    def test_auto_with_provider_support(self):
        """Auto mode + provider supports auto → auto mode."""
        spec = choose_asr_lang("auto", None, None, True)
        assert spec.mode == "auto"
        assert spec.lang is None
        assert spec.candidates == ("yue", "en", "zh")

    def test_auto_without_provider_support(self):
        """Auto mode + provider doesn't support auto → fixed with prior."""
        spec = choose_asr_lang("auto", None, None, False)
        assert spec.mode == "fixed"
        assert spec.lang == "yue"  # Default prior
        assert spec.prior == "yue"

    def test_prior_from_last_turn(self):
        """Prior language from last turn."""
        spec = choose_asr_lang("auto", None, "zh", False)
        assert spec.mode == "fixed"
        assert spec.lang == "zh"
        assert spec.prior == "zh"

    def test_prior_from_profile(self):
        """Prior language from profile preference."""
        spec = choose_asr_lang("auto", "en", None, False)
        assert spec.mode == "fixed"
        assert spec.lang == "en"
        assert spec.prior == "en"

    def test_prior_precedence(self):
        """Prior: last_turn > lang_pref > yue."""
        # Last turn takes precedence
        spec = choose_asr_lang("auto", "en", "zh", False)
        assert spec.lang == "zh"
        assert spec.prior == "zh"

        # Profile pref when no last turn
        spec = choose_asr_lang("auto", "en", None, False)
        assert spec.lang == "en"
        assert spec.prior == "en"

        # Default yue when neither present
        spec = choose_asr_lang("auto", None, None, False)
        assert spec.lang == "yue"
        assert spec.prior == "yue"

    def test_prior_recorded_in_auto_mode(self):
        """Prior is recorded even in auto mode (for trace)."""
        spec = choose_asr_lang("auto", "en", "zh", True)
        assert spec.mode == "auto"
        assert spec.prior == "zh"
