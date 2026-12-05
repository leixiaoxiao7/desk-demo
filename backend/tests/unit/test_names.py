"""Tests for name resolution."""
import pytest

from app.domain.names import resolve_name, NameResolution
from app.protocol.errors import DomainError, ErrorCode


class TestNameResolutionSpec:
    """Tests from §9.4 specification table - all must pass."""

    def test_case_1_full_explanation(self):
        """雷萧萧 + 雷電嘅雷，瀟灑嘅瀟 -> 雷瀟瀟"""
        result = resolve_name(
            name_heard="雷萧萧",
            spelling_explanation="雷電嘅雷，瀟灑嘅瀟",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "雷瀟瀟"
        assert result.changed_from_heard is True

    def test_case_2_surname_rule(self):
        """雷萧萧 + 瀟灑嘅瀟 -> 雷瀟瀟 (surname_rule)"""
        result = resolve_name(
            name_heard="雷萧萧",
            spelling_explanation="瀟灑嘅瀟",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "雷瀟瀟"
        assert "surname_rule" in result.methods

    def test_case_3_ambiguous_too_many_hints(self):
        """雷萧萧 + 雷電嘅雷，瀟灑嘅瀟，蕭何嘅蕭 -> NAME_SPELLING_UNCLEAR"""
        with pytest.raises(DomainError) as exc_info:
            resolve_name(
                name_heard="雷萧萧",
                spelling_explanation="雷電嘅雷，瀟灑嘅瀟，蕭何嘅蕭",
                reading_explanation=None,
                name_en=None
            )
        assert exc_info.value.code == ErrorCode.NAME_SPELLING_UNCLEAR
        assert exc_info.value.hint == "ask_each_char"

    def test_case_4_split_table(self):
        """章伟 + 弓长张 -> 张伟"""
        result = resolve_name(
            name_heard="章伟",
            spelling_explanation="弓长张",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "张伟"

    def test_case_5_no_change_needed(self):
        """张伟 + 弓长张，伟大的伟 -> 张伟, changed_from_heard=false"""
        result = resolve_name(
            name_heard="张伟",
            spelling_explanation="弓长张，伟大的伟",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "张伟"
        assert result.changed_from_heard is False

    def test_case_6_full_name_explanation(self):
        """李小明 + 木子李，小朋友嘅小，明天嘅明 -> 李小明"""
        result = resolve_name(
            name_heard="李小明",
            spelling_explanation="木子李，小朋友嘅小，明天嘅明",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "李小明"

    def test_case_7_reading_alias(self):
        """曾美華 + 曾經嘅曾，做姓讀增 -> reading_aliases={'曾': '增'}"""
        result = resolve_name(
            name_heard="曾美華",
            spelling_explanation="曾經嘅曾",
            reading_explanation="做姓讀增",
            name_en=None
        )
        assert result.name == "曾美華"
        assert result.reading_aliases == {"曾": "增"}

    def test_case_8_reading_without_homophone(self):
        """曾美華 + 做姓读 zēng -> NAME_SPELLING_UNCLEAR(ask_homophone)"""
        with pytest.raises(DomainError) as exc_info:
            resolve_name(
                name_heard="曾美華",
                spelling_explanation=None,
                reading_explanation="做姓读 zēng",
                name_en=None
            )
        assert exc_info.value.code == ErrorCode.NAME_SPELLING_UNCLEAR
        assert exc_info.value.hint == "ask_homophone"

    def test_case_9_no_explanation(self):
        """陳大文 + no explanation -> methods=['heard']"""
        result = resolve_name(
            name_heard="陳大文",
            spelling_explanation=None,
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "陳大文"
        assert result.methods == ["heard"]

    def test_case_10_compound_surname(self):
        """歐陽小美 + no explanation -> 歐陽小美"""
        result = resolve_name(
            name_heard="歐陽小美",
            spelling_explanation=None,
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "歐陽小美"

    def test_case_11_title_removal(self):
        """王小姐 + 三橫王 -> 王"""
        result = resolve_name(
            name_heard="王小姐",
            spelling_explanation="三橫王",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "王"

    def test_case_12_english_letters_comma(self):
        """Kerry + K, E, double L, Y -> Kelly"""
        result = resolve_name(
            name_heard="Kerry",
            spelling_explanation=None,
            reading_explanation=None,
            name_en="Kerry"
        )
        # Without explanation, no change
        assert result.name_en == "Kerry"

        # With letter explanation
        result = resolve_name(
            name_heard=None,
            spelling_explanation="K, E, double L, Y",
            reading_explanation=None,
            name_en="Kerry"
        )
        assert result.name_en == "Kelly"
        assert result.changed_from_heard is True

    def test_case_13_english_letters_in_full_name(self):
        """Kerry Chan + K, E, double L, Y -> Kelly Chan"""
        result = resolve_name(
            name_heard=None,
            spelling_explanation="K, E, double L, Y",
            reading_explanation=None,
            name_en="Kerry Chan"
        )
        assert result.name_en == "Kelly Chan"

    def test_case_14_nato_alphabet(self):
        """Kelly + K for kilo, E, L, L, Y -> Kelly"""
        result = resolve_name(
            name_heard=None,
            spelling_explanation="K for kilo, E, L, L, Y",
            reading_explanation=None,
            name_en="Kelly"
        )
        assert result.name_en == "Kelly"

    def test_case_15_name_too_long(self):
        """雷瀟瀟瀟瀟瀟瀟 -> NAME_INVALID (>6 chars)"""
        with pytest.raises(DomainError) as exc_info:
            resolve_name(
                name_heard="雷瀟瀟瀟瀟瀟瀟",
                spelling_explanation=None,
                reading_explanation=None,
                name_en=None
            )
        assert exc_info.value.code == ErrorCode.NAME_INVALID


class TestNameResolutionBoundary:
    """Additional boundary tests (10 extra cases)."""

    def test_homophone_different_characters(self):
        """Test homophone with different target character."""
        result = resolve_name(
            name_heard="张美华",
            spelling_explanation="美麗嘅美",
            reading_explanation="张讀章",
            name_en=None
        )
        assert result.name == "张美华"
        assert result.reading_aliases == {"张": "章"}

    def test_mixed_traditional_simplified(self):
        """Test mixed Traditional and Simplified characters."""
        result = resolve_name(
            name_heard="陈小明",
            spelling_explanation="耳東陳，小朋友嘅小",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "陳小明"

    def test_explanation_order_shuffled(self):
        """Test that explanation order doesn't matter for matching."""
        result = resolve_name(
            name_heard="李小明",
            spelling_explanation="明天嘅明，木子李，小朋友嘅小",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "李小明"

    def test_title_doctor(self):
        """Test removal of doctor title."""
        result = resolve_name(
            name_heard="陳大文醫生",
            spelling_explanation="耳東陳",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "陳大文"

    def test_title_mr(self):
        """Test removal of Mr title."""
        result = resolve_name(
            name_heard="Mr Chan",
            spelling_explanation=None,
            reading_explanation=None,
            name_en="Mr Chan"
        )
        assert result.name_en == "Chan"

    def test_single_character_name(self):
        """Test single character Chinese name."""
        result = resolve_name(
            name_heard="王",
            spelling_explanation="三橫王",
            reading_explanation=None,
            name_en=None
        )
        assert result.name == "王"

    def test_reading_pronounced_like(self):
        """Test English 'pronounced like' pattern."""
        result = resolve_name(
            name_heard="曾家明",
            spelling_explanation="曾經嘅曾",
            reading_explanation="pronounced like 增",
            name_en=None
        )
        assert result.reading_aliases == {"曾": "增"}

    def test_letters_no_english_name(self):
        """Test letter spelling without existing English name."""
        result = resolve_name(
            name_heard=None,
            spelling_explanation="K, E, L, L, Y",
            reading_explanation=None,
            name_en=None
        )
        assert result.name_en == "Kelly"

    def test_nato_alphabet_mixed(self):
        """Test NATO alphabet mixed with regular letters."""
        result = resolve_name(
            name_heard=None,
            spelling_explanation="alpha, B, charlie",
            reading_explanation=None,
            name_en=None
        )
        assert result.name_en == "Abc"

    def test_empty_input_error(self):
        """Test that empty input raises error."""
        with pytest.raises(DomainError) as exc_info:
            resolve_name(
                name_heard="",
                spelling_explanation=None,
                reading_explanation=None,
                name_en=None
            )
        assert exc_info.value.code == ErrorCode.NAME_INVALID


class TestWordHintEdgeCases:
    """Test edge cases for word hint extraction."""

    def test_word_hint_char_not_in_word(self):
        """Test that word hint is ignored if char not in word."""
        # 電 is not in 雷電, so this hint should be ignored
        result = resolve_name(
            name_heard="雷萧",
            spelling_explanation="雷雨嘅電",  # 電 not in 雷雨
            reading_explanation=None,
            name_en=None
        )
        # Should not change since hint is invalid
        assert result.name == "雷萧"

    def test_duplicate_chars_in_name(self):
        """Test name with duplicate characters."""
        result = resolve_name(
            name_heard="萧萧",
            spelling_explanation="瀟灑嘅瀟",
            reading_explanation=None,
            name_en=None
        )
        # Both 萧 should be changed to 瀟
        assert result.name == "瀟瀟"

    def test_surname_split_traditional_simplified(self):
        """Test surname split with both Traditional and Simplified."""
        # Test Traditional
        result1 = resolve_name(
            name_heard="章伟",
            spelling_explanation="弓長張",
            reading_explanation=None,
            name_en=None
        )
        assert result1.name == "張伟"

        # Test Simplified
        result2 = resolve_name(
            name_heard="章伟",
            spelling_explanation="弓长张",
            reading_explanation=None,
            name_en=None
        )
        assert result2.name == "张伟"


class TestEnglishNameHandling:
    """Test English name processing."""

    def test_double_letter_pattern(self):
        """Test 'double X' pattern."""
        result = resolve_name(
            name_heard=None,
            spelling_explanation="S, A, double L, Y",
            reading_explanation=None,
            name_en=None
        )
        assert result.name_en == "Sally"

    def test_letters_with_hyphens(self):
        """Test that hyphenated names pass validation."""
        result = resolve_name(
            name_heard=None,
            spelling_explanation=None,
            reading_explanation=None,
            name_en="Mary-Jane"
        )
        assert result.name_en == "Mary-Jane"

    def test_letters_with_apostrophe(self):
        """Test that names with apostrophes pass validation."""
        result = resolve_name(
            name_heard=None,
            spelling_explanation=None,
            reading_explanation=None,
            name_en="O'Brien"
        )
        assert result.name_en == "O'Brien"

    def test_english_name_too_long(self):
        """Test that overly long English names fail validation."""
        with pytest.raises(DomainError) as exc_info:
            resolve_name(
                name_heard=None,
                spelling_explanation=None,
                reading_explanation=None,
                name_en="A" * 50  # 50 chars, limit is 40
            )
        assert exc_info.value.code == ErrorCode.NAME_INVALID


class TestSpellingNoteGeneration:
    """Test spelling note generation."""

    def test_spelling_note_order(self):
        """Test that spelling notes maintain order."""
        result = resolve_name(
            name_heard="李小明",
            spelling_explanation="木子李，小朋友嘅小，明天嘅明",
            reading_explanation=None,
            name_en=None
        )
        assert result.spelling_note is not None
        # Should contain all three hints
        assert "木子李" in result.spelling_note
        assert "小朋友嘅小" in result.spelling_note
        assert "明天嘅明" in result.spelling_note

    def test_spelling_note_with_reading(self):
        """Test spelling note includes reading explanation."""
        result = resolve_name(
            name_heard="曾美華",
            spelling_explanation="曾經嘅曾",
            reading_explanation="做姓讀增",
            name_en=None
        )
        assert result.spelling_note is not None
        assert "曾經嘅曾" in result.spelling_note or "做姓讀增" in result.spelling_note

    def test_spelling_note_letters(self):
        """Test spelling note for letter spelling."""
        result = resolve_name(
            name_heard=None,
            spelling_explanation="K, E, L, L, Y",
            reading_explanation=None,
            name_en="Kerry"
        )
        assert result.spelling_note == "K-E-L-L-Y"


class TestReadingAlignment:
    """Test Unihan reading alignment feature (§9.3 P1)."""

    def test_reading_alignment_zhang(self):
        """章美華 -> 張美華 via mandarin reading zhang when hints misaligned."""
        result = resolve_name(
            name_heard="章美華",
            spelling_explanation="弓長張，華夏嘅華，美麗嘅美",
            reading_explanation=None,
            name_en=None
        )
        # With 3 hints and 3 unconfirmed chars, reading alignment should map 章->張
        assert result.name == "張美華"
        assert result.changed_from_heard is True

    def test_reading_alignment_zeng(self):
        """曾美華 -> 增美華 via mandarin reading zeng when hints misaligned."""
        result = resolve_name(
            name_heard="曾美華",
            spelling_explanation="華夏嘅華，增加嘅增，美麗嘅美",
            reading_explanation=None,
            name_en=None
        )
        # Both 曾 and 增 share reading "zeng", should align
        assert result.name == "增美華"
        assert result.changed_from_heard is True

    def test_no_alignment_different_readings(self):
        """Test that chars with different readings don't align."""
        result = resolve_name(
            name_heard="雷志山",
            spelling_explanation="雷電嘅雷，志氣嘅志",
            reading_explanation=None,
            name_en=None
        )
        # 山 has no hint, should stay as-is
        assert result.name == "雷志山"

    def test_alignment_with_fallback_table(self):
        """Test that alignment works with fallback table chars."""
        # Test with chars in fallback: 章/張 both have "zhang" reading
        result = resolve_name(
            name_heard="章欣先",
            spelling_explanation="弓長張，欣賞嘅欣，先生嘅先",
            reading_explanation=None,
            name_en=None
        )
        # Should map 章->張 via reading alignment
        assert "張" in result.name

