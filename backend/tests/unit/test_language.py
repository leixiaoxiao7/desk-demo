"""Tests for language detection and reply language selection."""
import pytest

from app.voice.language import decide_langs, detect_lang, is_short


class TestDetectLang:
    """Test language detection from text."""

    def test_cantonese_markers(self):
        """Cantonese-specific characters detected."""
        assert detect_lang("我係香港人") == "yue"  # 係
        assert detect_lang("佢哋嚟咗") == "yue"  # 佢哋嚟咗
        assert detect_lang("有冇啲嘢") == "yue"  # 冇啲嘢

    def test_cantonese_words(self):
        """Cantonese-specific words detected."""
        assert detect_lang("係咪你呀") == "yue"
        assert detect_lang("而家點樣") == "yue"
        assert detect_lang("聽日見") == "yue"

    def test_simplified_chinese(self):
        """Simplified-only characters → Mandarin."""
        assert detect_lang("这是简体字") == "zh"
        assert detect_lang("没问题") == "zh"

    def test_traditional_chinese_non_cantonese(self):
        """Traditional without Cantonese markers → Cantonese (HK context)."""
        assert detect_lang("這是傳統字") == "yue"

    def test_english(self):
        """English text detected."""
        assert detect_lang("hello world") == "en"
        assert detect_lang("I want to book") == "en"

    def test_no_text(self):
        """Empty or punctuation-only → None."""
        assert detect_lang("") is None
        assert detect_lang("...") is None

    def test_latin_heavy_mixed(self):
        """More Latin words than CJK → English."""
        assert detect_lang("I want book 一個") == "en"

    def test_ambiguous(self):
        """Ambiguous short text → None."""
        # Numbers only
        assert detect_lang("123") is None


class TestIsShort:
    """Test short utterance detection."""

    def test_short_cjk(self):
        """< 4 CJK chars is short."""
        assert is_short("好") is True
        assert is_short("OK啦") is True
        assert is_short("明白") is True

    def test_short_english(self):
        """< 3 Latin words is short."""
        assert is_short("yes") is True
        assert is_short("ok sure") is True

    def test_long_cjk(self):
        """>= 4 CJK chars is not short."""
        assert is_short("我想預約醫生") is False

    def test_long_english(self):
        """>= 3 Latin words is not short."""
        assert is_short("I want to book") is False


class TestDecideLangs:
    """Test user and reply language decision."""

    def test_explicit_mode(self):
        """User selected specific language."""
        user, reply, conflict = decide_langs("yue", None, "hello", None, None)
        assert user == "yue"
        assert reply == "yue"
        assert conflict is False

    def test_heuristic_detection(self):
        """Auto mode uses text heuristic."""
        user, reply, conflict = decide_langs("auto", None, "我係香港人", None, None)
        assert user == "yue"
        assert reply == "yue"

    def test_asr_fallback(self):
        """Falls back to ASR report when heuristic unclear."""
        user, reply, conflict = decide_langs("auto", "en", "123", None, None)
        assert user == "en"
        assert reply == "en"

    def test_conflict_detection(self):
        """Spoken language wins when the recognizer and the script disagree."""
        user, reply, conflict = decide_langs("auto", "en", "我係香港人", None, None)
        assert user == "en"
        assert reply == "en"
        assert conflict is True

    def test_spoken_mandarin_is_not_relabelled_cantonese(self):
        """Plain Mandarin has no Cantonese particles, but ASR already said zh."""
        user, reply, conflict = decide_langs("auto", "zh", "你好我想问一下", "en", None)
        assert user == "zh"
        assert reply == "zh"
        assert conflict is True

    def test_short_spoken_utterance_keeps_previous_reply(self):
        """A short clip does not switch the reply language."""
        user, reply, conflict = decide_langs("auto", "zh", "好", "en", None)
        assert user == "zh"
        assert reply == "en"
        assert conflict is True

    def test_stickiness_short_utterance(self):
        """Short utterances don't change reply language."""
        user, reply, conflict = decide_langs("auto", None, "好", "en", None)
        assert user == "yue"  # Detected as Cantonese
        assert reply == "en"  # Sticks to previous reply language
        assert conflict is False

    def test_long_utterance_switches(self):
        """Long utterances can switch reply language."""
        user, reply, conflict = decide_langs(
            "auto", None, "我想預約醫生", "en", None
        )
        assert user == "yue"
        assert reply == "yue"  # Switches from en to yue

    def test_priority_chain(self):
        """Typed input with no ASR language: heuristic, then previous, preference, yue."""
        # No heuristic, no ASR, no prev, no pref → yue
        user, reply, conflict = decide_langs("auto", None, "123", None, None)
        assert user == "yue"

        # With lang_pref
        user, reply, conflict = decide_langs("auto", None, "123", None, "zh")
        assert user == "zh"

        # With prev_reply (overrides pref)
        user, reply, conflict = decide_langs("auto", None, "123", "en", "zh")
        assert user == "en"

    def test_english_speech_labelled_cantonese_replies_in_english(self):
        """zh-HK recognizer won on English speech: Latin-only transcript is English."""
        user, reply, conflict = decide_langs(
            "auto", "yue", "Hello。Can you hear me?", "yue", None
        )
        assert user == "en"
        assert reply == "en"
        assert conflict is True

    def test_english_speech_labelled_mandarin_replies_in_english(self):
        user, reply, _ = decide_langs("auto", "zh", "I want to book a doctor", None, None)
        assert (user, reply) == ("en", "en")

    def test_code_switched_cantonese_stays_cantonese(self):
        """Any CJK in the transcript keeps the recognizer's Chinese label."""
        user, reply, _ = decide_langs("auto", "yue", "我想 book a body check", None, None)
        assert (user, reply) == ("yue", "yue")

    def test_short_english_still_keeps_previous_reply(self):
        user, reply, _ = decide_langs("auto", "yue", "Hello", "yue", None)
        assert (user, reply) == ("en", "yue")
