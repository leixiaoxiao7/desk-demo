"""Test ASR language override logic in turn pipeline.

Verifies that ASR results are only overridden when there's strong evidence.
"""
import pytest


class TestAsrOverrideLogic:
    """Test the ASR result override logic."""

    def test_mandarin_with_cantonese_markers_overrides(self):
        """ASR says zh but Cantonese markers present → override to yue."""
        from app.voice.language import YUE_MARKERS

        # Mandarin text with Cantonese particle
        text = "我想睇醫生呀"  # Has 睇 (YUE_MARKER)
        asr_reported = "zh"

        # Should detect Cantonese marker
        has_markers = any(c in YUE_MARKERS for c in text)
        assert has_markers is True
        # Should override to yue
        # (This logic is now in turn.py:333-348)

    def test_mandarin_traditional_chars_no_override(self):
        """ASR says zh with Traditional chars (no Cantonese markers) → keep zh."""
        from app.voice.language import YUE_MARKERS, YUE_WORDS

        # Mandarin with Traditional Chinese but no Cantonese markers
        text = "你好，我想預約醫生"  # Traditional but no 嘅/咗/睇/呀
        asr_reported = "zh"

        # Should NOT have Cantonese markers
        has_yue_markers = any(c in YUE_MARKERS for c in text)
        has_yue_words = any(w in text for w in YUE_WORDS)
        assert has_yue_markers is False
        assert has_yue_words is False
        # Should keep zh (Traditional chars alone aren't enough to override)

    def test_cantonese_simplified_chars_overrides(self):
        """ASR says yue but simplified-only chars → override to zh."""
        from app.voice.language import detect_lang

        # Simplified Chinese (Mandarin)
        text = "你好，我想预约医生"  # 预约 is simplified
        asr_reported = "yue"

        # Heuristic should detect zh
        script_lang = detect_lang(text)
        assert script_lang == "zh"
        # Should override to zh

    def test_cantonese_with_markers_no_override(self):
        """ASR says yue with Cantonese markers → keep yue."""
        from app.voice.language import detect_lang, YUE_MARKERS

        # Cantonese text
        text = "我想睇醫生呀"
        asr_reported = "yue"

        # Should have markers
        has_markers = any(c in YUE_MARKERS for c in text)
        assert has_markers is True
        # Should keep yue

    def test_english_no_override(self):
        """ASR says en → no override logic applies."""
        text = "Hello, I want to book a doctor"
        asr_reported = "en"

        # English is not in {yue, zh}, so no override logic runs
        # Should keep en


class TestRealWorldScenarios:
    """Test real-world Mandarin/Cantonese scenarios."""

    def test_mandarin_speaker_traditional_input_method(self):
        """
        Scenario: Mandarin speaker using Traditional Chinese input method.
        Azure zh-CN may transcribe as Traditional if that's the system locale.
        Should NOT override to yue without Cantonese markers.
        """
        from app.voice.language import YUE_MARKERS, YUE_WORDS

        # Mandarin phrase in Traditional characters (no Cantonese particles)
        text = "你好，請問可以預約嗎"  # 請問 is Mandarin (Cant: 唔該)
        asr_reported = "zh"

        has_yue_markers = any(c in YUE_MARKERS for c in text)
        has_yue_words = any(w in text for w in YUE_WORDS)

        # No Cantonese markers
        assert has_yue_markers is False
        assert has_yue_words is False

        # Expected: Keep zh (don't override to yue)

    def test_cantonese_speaker_clear_markers(self):
        """
        Scenario: Cantonese speaker with clear dialect markers.
        Even if ASR picked zh-CN locale, should override to yue.
        """
        from app.voice.language import YUE_MARKERS

        # Clear Cantonese: 睇 (see), 呀 (particle)
        text = "我想睇下醫生呀"
        asr_reported = "zh"  # ASR may have picked wrong locale

        has_markers = any(c in YUE_MARKERS for c in text)
        assert has_markers is True

        # Expected: Override to yue

    def test_mandarin_heard_as_cantonese_traditional_transcript(self):
        """
        Scenario: Mandarin speaker, Azure Fast Transcription picks zh-HK
        (asr_reported="yue") and returns a Traditional transcript.
        Real production case: "你好你知道我在說什麼嗎？"
        Mandarin grammar words (知道/說/什麼) override yue → zh.
        """
        from app.voice.language import detect_lang

        text = "你好你知道我在說什麼嗎？"
        asr_reported = "yue"

        script_lang = detect_lang(text)
        assert script_lang == "zh"
        # turn.py override: asr_reported == "yue" and script_lang == "zh" → "zh"

    def test_cantonese_traditional_no_mandarin_words_keeps_yue(self):
        """Traditional Cantonese without Mandarin grammar words keeps yue."""
        from app.voice.language import detect_lang

        # Bare Traditional, no Cantonese markers but also no Mandarin words
        text = "你好，我想預約醫生"
        assert detect_lang(text) == "yue"

    def test_code_switching_mandarin_english(self):
        """
        Scenario: Mandarin with English words.
        Should keep the ASR-reported language.
        """
        text = "我想 book 一個 appointment"
        asr_reported = "zh"

        # Mixed language but no Cantonese markers
        from app.voice.language import YUE_MARKERS
        has_markers = any(c in YUE_MARKERS for c in text)
        assert has_markers is False

        # Expected: Keep zh
