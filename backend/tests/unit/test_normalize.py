"""Tests for normalize module."""
import pytest

from app.voice.normalize import (
    CN_DIGITS,
    normalize_phone,
    normalize_ref,
    normalize_transcript,
    to_digits,
)


class TestNormalizeTranscript:
    """Test transcript normalization."""

    def test_nfkc_full_width_to_half_width(self):
        """Full-width characters converted to half-width."""
        assert normalize_transcript("１２３ＡＢＣ") == "123ABC"

    def test_whitespace_collapse(self):
        """Multiple spaces collapsed to single space."""
        assert normalize_transcript("hello    world") == "hello world"
        assert normalize_transcript("hello\t\nworld") == "hello world"

    def test_strip_edges(self):
        """Leading/trailing whitespace removed."""
        assert normalize_transcript("  hello  ") == "hello"

    def test_no_character_substitution(self):
        """Does not change character choice."""
        # Traditional characters preserved
        assert normalize_transcript("這是繁體字") == "這是繁體字"
        # Simplified characters preserved
        assert normalize_transcript("这是简体字") == "这是简体字"


class TestToDigits:
    """Test Chinese digit to Arabic conversion."""

    def test_chinese_digits(self):
        """Chinese numerals converted to digits."""
        assert to_digits("一二三四五六七八") == "12345678"
        assert to_digits("零一二三四五六七八九") == "0123456789"

    def test_alternative_forms(self):
        """Alternative forms handled."""
        assert to_digits("幺") == "1"  # Phone pronunciation
        assert to_digits("兩") == "2"  # Traditional
        assert to_digits("两") == "2"  # Simplified
        assert to_digits("〇") == "0"  # Circle zero

    def test_mixed_arabic_chinese(self):
        """Mixed input handled."""
        assert to_digits("6二3四5六7八") == "62345678"

    def test_remove_separators(self):
        """Spaces and hyphens removed."""
        assert to_digits("6234 5678") == "62345678"
        assert to_digits("6234-5678") == "62345678"

    def test_remove_hk_prefix(self):
        """Hong Kong country code removed."""
        assert to_digits("+85262345678") == "62345678"
        assert to_digits("85262345678") == "62345678"

    def test_only_digits_extracted(self):
        """Non-digit text ignored."""
        assert to_digits("電話號碼：62345678") == "62345678"


class TestNormalizePhone:
    """Test phone number validation."""

    def test_valid_8_digit(self):
        """Valid 8-digit HK numbers."""
        assert normalize_phone("62345678") == "62345678"
        assert normalize_phone("91234567") == "91234567"

    def test_first_digit_range(self):
        """First digit must be 2-9."""
        assert normalize_phone("12345678") is None  # Starts with 1
        assert normalize_phone("02345678") is None  # Starts with 0

    def test_chinese_digits(self):
        """Chinese numerals accepted."""
        assert normalize_phone("六二三四五六七八") == "62345678"

    def test_with_separators(self):
        """Handles formatted input."""
        assert normalize_phone("6234 5678") == "62345678"
        assert normalize_phone("6234-5678") == "62345678"

    def test_with_prefix(self):
        """Country code removed."""
        assert normalize_phone("+852 6234 5678") == "62345678"

    def test_wrong_length(self):
        """Wrong length rejected."""
        assert normalize_phone("1234567") is None  # 7 digits
        assert normalize_phone("123456789") is None  # 9 digits


class TestNormalizeRef:
    """Test appointment reference validation."""

    def test_valid_6_digit(self):
        """Valid 6-digit references."""
        assert normalize_ref("246810") == "246810"
        assert normalize_ref("000000") == "000000"

    def test_chinese_digits(self):
        """Chinese numerals accepted."""
        assert normalize_ref("二四六八一零") == "246810"

    def test_wrong_length(self):
        """Wrong length rejected."""
        assert normalize_ref("12345") is None  # 5 digits
        assert normalize_ref("1234567") is None  # 7 digits
