"""Tests for language detection and reply language selection."""
import pytest

from app.voice.language import (
    correct_asr_lang,
    decide_langs,
    detect_confirmation,
    detect_lang,
    detect_switch_request,
    is_short,
)


class TestCorrectAsrLang:
    """The zh-HK recognizer renders Mandarin speech in Traditional characters
    and often labels it "yue". Traditional script alone must not flip an
    established Mandarin conversation to Cantonese."""

    def test_mandarin_mislabelled_yue_keeps_mandarin(self):
        """Production case: 8 Mandarin turns, then this turn flipped the call."""
        text = "小朋友叫雷德貴，我的聯絡號碼是12345678。"
        assert correct_asr_lang("yue", text, "zh") == "zh"

    def test_bare_traditional_no_evidence_keeps_prior(self):
        assert correct_asr_lang("yue", "你好，我想預約醫生", "zh") == "zh"

    def test_real_cantonese_still_switches(self):
        """Positive Cantonese evidence must still win."""
        assert correct_asr_lang("yue", "我想睇醫生呀", "zh") == "yue"
        assert correct_asr_lang("zh", "我哋想預約", "yue") == "yue"

    def test_real_mandarin_switches_from_cantonese(self):
        assert correct_asr_lang("zh", "我想预约医生", "yue") == "zh"

    def test_first_turn_keeps_asr_label(self):
        """No established language: trust the recognizer."""
        assert correct_asr_lang("yue", "你好，我想預約醫生", None) == "yue"
        assert correct_asr_lang("zh", "你好", None) == "zh"

    def test_english_and_empty_passthrough(self):
        assert correct_asr_lang("en", "Hello there", "zh") == "en"
        assert correct_asr_lang(None, "whatever", "zh") is None
        assert correct_asr_lang("yue", "", "zh") == "yue"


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

    def test_traditional_script_mandarin_grammar(self):
        """Traditional script with Mandarin grammar words → Mandarin.

        Azure's zh-HK recognizer transcribes Mandarin speech in Traditional
        characters; written Cantonese would use 講/乜/冇 instead of 說/什麼/沒有.
        """
        assert detect_lang("你好你知道我在說什麼嗎？") == "zh"
        assert detect_lang("請問為什麼不可以預約") == "zh"
        assert detect_lang("我沒有收到確認信息") == "zh"
        assert detect_lang("是不是陳醫生") == "zh"

    def test_english(self):
        """English text detected."""
        assert detect_lang("hello world") == "en"
        assert detect_lang("I want to book") == "en"

    def test_other_languages_answered_in_english(self):
        """Languages the desk does not speak → English."""
        assert detect_lang("こんにちは、予約したいです") == "en"  # Japanese (kana + Han)
        assert detect_lang("안녕하세요") == "en"  # Korean
        assert detect_lang("Здравствуйте") == "en"  # Russian
        assert detect_lang("สวัสดี") == "en"  # Thai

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
        # No conflict: heuristic now correctly returns zh for plain Chinese
        assert conflict is False

    def test_short_spoken_utterance_keeps_previous_reply(self):
        """A short clip does not switch the reply language."""
        user, reply, conflict = decide_langs("auto", "zh", "好", "en", None)
        assert user == "zh"
        assert reply == "en"
        # No conflict: heuristic now returns zh for ambiguous Chinese
        assert conflict is False

    def test_stickiness_short_utterance(self):
        """Short utterances don't change reply language."""
        user, reply, conflict = decide_langs("auto", None, "好", "en", None)
        # Heuristic now defaults to zh for ambiguous Chinese (no Cantonese markers)
        assert user == "zh"  # Changed from yue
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
        """Typed input with no ASR language: heuristic, then previous, preference, yue fallback."""
        # No heuristic (numbers), no ASR, no prev, no pref → yue (HK context default)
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

    def test_asr_zh_traditional_script_no_flip(self):
        """ASR said Mandarin; Traditional script alone must not flip to Cantonese."""
        user, reply, conflict = decide_langs(
            "auto", "zh", "你好，我想預約醫生", None, None
        )
        assert (user, reply) == ("zh", "zh")

    def test_asr_zh_cantonese_markers_flip(self):
        """ASR said Mandarin but real Cantonese markers present → Cantonese."""
        user, reply, _ = decide_langs("auto", "zh", "我想睇醫生呀", None, None)
        assert (user, reply) == ("yue", "yue")

    def test_asr_yue_mandarin_grammar_words_flip(self):
        """ASR said Cantonese but text is Traditional-script Mandarin → Mandarin."""
        user, reply, conflict = decide_langs(
            "auto", "yue", "你好你知道我在說什麼嗎？", None, None
        )
        assert (user, reply) == ("zh", "zh")
        assert conflict is True

    def test_english_speech_after_chinese_turns_replies_english(self):
        """Production case: English clip won by the zh-HK recognizer mid-call.

        Transcript "Hello。I would like to book an appointment。" keeps the
        recognizer's Chinese punctuation but has no CJK, so the reply is English
        even though the previous turns were Mandarin.
        """
        user, reply, conflict = decide_langs(
            "auto", "yue", "Hello。I would like to book an appointment。", "zh", None
        )
        assert (user, reply) == ("en", "en")
        assert conflict is True

    def test_japanese_speech_labelled_chinese_replies_english(self):
        """Kana in the transcript means the caller is not a Chinese speaker."""
        user, reply, _ = decide_langs("auto", "yue", "こんにちは、予約したい", None, None)
        assert (user, reply) == ("en", "en")

    def test_asr_yue_bare_greeting_no_flip(self):
        """ASR said Cantonese; a bare neutral greeting gives no Mandarin evidence."""
        user, reply, _ = decide_langs("auto", "yue", "你好", None, None)
        assert (user, reply) == ("yue", "yue")

    def test_switch_request_mandarin_traditional(self):
        """Production case: caller asks for Mandarin in Traditional script."""
        user, reply, conflict = decide_langs(
            "auto", "yue", "你可以用普通話回覆我嗎？", "yue", None
        )
        assert (user, reply) == ("zh", "zh")
        assert conflict is False

    def test_switch_request_mandarin_simplified(self):
        user, reply, _ = decide_langs("auto", None, "请用普通话回复我", "yue", None)
        assert (user, reply) == ("zh", "zh")

    def test_switch_request_english(self):
        user, reply, _ = decide_langs("auto", "yue", "Can you speak English?", "yue", None)
        assert (user, reply) == ("en", "en")

    def test_switch_request_cantonese(self):
        user, reply, _ = decide_langs("auto", None, "可唔可以講廣東話呀？", "zh", None)
        assert (user, reply) == ("yue", "yue")

    def test_switch_request_beats_stickiness(self):
        """An explicit request unlocks a conversation stuck on the prior language."""
        user, reply, _ = decide_langs("auto", "zh", "你可以用普通話回覆我嗎？", "yue", None)
        assert (user, reply) == ("zh", "zh")

    def test_language_mention_without_verb_no_switch(self):
        """Talking *about* a language is not a switch request."""
        assert detect_switch_request("普通話好難學") is None
        # Falls through to the normal heuristic path (Traditional 話 → yue).
        user, reply, _ = decide_langs("auto", None, "普通話好難學", "yue", None)
        assert (user, reply) == ("yue", "yue")

    def test_switch_request_production_mandarin_caller(self):
        """Production case (C690588): Mandarin speech labelled yue, written in
        Traditional. The caller spoke Mandarin, so user_lang is zh too."""
        user, reply, _ = decide_langs(
            "auto", "yue", "你能用普通話回答我嗎？我聽不懂廣東話。", "yue", None
        )
        assert (user, reply) == ("zh", "zh")

    def test_cantonese_request_for_english_is_spoken_cantonese(self):
        user, reply, _ = decide_langs("auto", "yue", "可唔可以講英文呀？", "yue", None)
        assert (user, reply) == ("yue", "en")

    def test_cantonese_request_for_mandarin_is_spoken_cantonese(self):
        user, reply, _ = decide_langs("auto", "yue", "你可唔可以講普通話？", "yue", None)
        assert (user, reply) == ("yue", "zh")


class TestTraditionalMandarinMarkers:
    """Spoken Cantonese is written 聽唔明/可唔可以/呢個/我哋; these words
    only appear when Mandarin was transcribed in Traditional script."""

    @pytest.mark.parametrize(
        "text",
        ["我聽不懂你說的", "你能幫我預約嗎", "這個醫生幾點有空", "我們想預約", "能不能幫我看一下"],
    )
    def test_flip_yue_label_to_mandarin(self, text):
        assert correct_asr_lang("yue", text, "yue") == "zh"

    @pytest.mark.parametrize("text", ["我哋想預約", "呢個醫生幾點有得睇", "我聽唔明"])
    def test_cantonese_stays_cantonese(self, text):
        assert correct_asr_lang("yue", text, "yue") == "yue"


class TestStickyLang:
    """A caller's explicit language request sticks for the whole session.

    Production case: profile prefers Cantonese, caller asked for Mandarin,
    and two turns later the desk answered in Cantonese again.
    """

    def test_sticky_forces_reply_over_heuristic(self):
        """Caller speaks Cantonese but asked for Mandarin earlier."""
        user, reply, _ = decide_langs(
            "auto", None, "幫我推薦個醫生啦", "zh", "yue", sticky_lang="zh"
        )
        assert user == "yue"  # user_lang still tracks what they spoke
        assert reply == "zh"  # reply stays Mandarin

    def test_sticky_forces_reply_over_asr(self):
        """zh-HK recognizer labels the turn yue; the reply must stay Mandarin."""
        user, reply, _ = decide_langs(
            "auto", "yue", "能用黃美玲嗎", "yue", None, sticky_lang="zh"
        )
        assert reply == "zh"

    def test_sticky_applies_to_short_utterances(self):
        user, reply, _ = decide_langs(
            "auto", None, "好", "yue", None, sticky_lang="zh"
        )
        assert reply == "zh"

    def test_explicit_switch_request_beats_sticky(self):
        """Asking for Cantonese later replaces the Mandarin override."""
        user, reply, _ = decide_langs(
            "auto", None, "可唔可以講廣東話呀？", "zh", None, sticky_lang="zh"
        )
        assert (user, reply) == ("yue", "yue")

    def test_no_sticky_keeps_old_behavior(self):
        user, reply, _ = decide_langs("auto", None, "我係香港人", None, None)
        assert (user, reply) == ("yue", "yue")

    def test_explicit_mode_ignores_sticky(self):
        """UI language selection still wins over everything."""
        user, reply, _ = decide_langs(
            "en", None, "你可以用普通話回覆我嗎？", None, None, sticky_lang="zh"
        )
        assert (user, reply) == ("en", "en")


class TestDetectConfirmation:
    """Spoken/typed answers to a pending confirmation card."""

    @pytest.mark.parametrize(
        "text",
        ["确认", "確認", "確認。", "好", "好呀", "好的", "可以", "可以啦",
         "冇問題", "没问题", "是的", "係", "OK", "okay", "yes", "confirm", "嗯"],
    )
    def test_confirm_phrases(self, text):
        assert detect_confirmation(text) == "confirm"

    @pytest.mark.parametrize(
        "text",
        ["取消", "取消。", "算了", "罷了", "唔要", "唔要呀", "不要", "先唔要",
         "cancel", "no", "nope"],
    )
    def test_cancel_phrases(self, text):
        assert detect_confirmation(text) == "cancel"

    @pytest.mark.parametrize(
        "text",
        [
            "可以嗎？",  # a question, not an answer (嗎 is not stripped)
            "帮我确认一下时段",  # contains 确认 but is a request
            "確認醫生名先",  # request containing 確認
            "今天天气好",  # ends with 好 but is a sentence
            "好，但我想改到十点",  # trailing change request
            "唔該",  # thanks, not an answer
            "",  # blank
            "九點啦",  # slot pick
        ],
    )
    def test_non_answers(self, text):
        assert detect_confirmation(text) is None
