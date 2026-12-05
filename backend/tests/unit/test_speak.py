"""Tests for display and spoken formatting.

Each cell in §6.6 pronunciation table must have a test.
"""
import pytest
from datetime import date

from app.voice.speak import (
    format_date,
    format_money,
    format_phone,
    format_ref,
    format_time,
    normalize_for_tts,
)


class TestFormatTime:
    """Test time formatting per §6.6 table."""

    def test_1430_yue_spoken(self):
        """14:30 in Cantonese spoken."""
        assert format_time("14:30", "yue", spoken=True) == "下晝兩點半"

    def test_1430_en_spoken(self):
        """14:30 in English spoken."""
        assert format_time("14:30", "en", spoken=True) == "2:30 pm"

    def test_1430_zh_spoken(self):
        """14:30 in Mandarin spoken."""
        assert format_time("14:30", "zh", spoken=True) == "下午两点半"

    def test_0900_yue_spoken(self):
        """09:00 in Cantonese spoken."""
        assert format_time("09:00", "yue", spoken=True) == "朝早九點"

    def test_0900_en_spoken(self):
        """09:00 in English spoken."""
        assert format_time("09:00", "en", spoken=True) == "9 am"

    def test_0900_zh_spoken(self):
        """09:00 in Mandarin spoken."""
        assert format_time("09:00", "zh", spoken=True) == "上午九点"

    def test_display_unchanged(self):
        """Display format keeps original."""
        assert format_time("14:30", "yue", spoken=False) == "14:30"
        assert format_time("09:00", "en", spoken=False) == "09:00"

    def test_non_half_hour(self):
        """Non-30-minute times."""
        assert format_time("14:15", "yue", spoken=True) == "下晝兩點十五分"
        assert format_time("09:45", "en", spoken=True) == "9:45 am"


class TestFormatDate:
    """Test date formatting per §6.6 table."""

    def test_20261209_yue_spoken(self):
        """2026-12-09 (Wednesday) in Cantonese spoken."""
        d = date(2026, 12, 9)  # Wednesday
        result = format_date(d, "yue", spoken=True)
        assert result == "12月9號，星期三"

    def test_20261209_en_spoken(self):
        """2026-12-09 in English spoken."""
        d = date(2026, 12, 9)
        result = format_date(d, "en", spoken=True)
        assert result == "Wednesday 9 December"

    def test_20261209_zh_spoken(self):
        """2026-12-09 in Mandarin spoken."""
        d = date(2026, 12, 9)
        result = format_date(d, "zh", spoken=True)
        assert result == "12月9日，星期三"

    def test_date_from_string(self):
        """Accepts ISO string."""
        result = format_date("2026-12-09", "yue", spoken=True)
        assert "12月9" in result

    def test_display_format_english(self):
        """Display format for English."""
        d = date(2026, 12, 9)
        result = format_date(d, "en", spoken=False)
        assert result == "9 December 2026"

    def test_display_format_chinese(self):
        """Display format for Chinese."""
        d = date(2026, 12, 9)
        result = format_date(d, "yue", spoken=False)
        assert result == "2026年12月9日"


class TestFormatPhone:
    """Test phone formatting per §6.6 table."""

    def test_62345678_yue_spoken(self):
        """8-digit phone in Cantonese spoken (digit by digit)."""
        result = format_phone("62345678", "yue", spoken=True)
        assert result == "六二三四，五六七八"

    def test_62345678_en_spoken(self):
        """8-digit phone in English spoken."""
        result = format_phone("62345678", "en", spoken=True)
        assert result == "six two three four，five six seven eight"

    def test_62345678_zh_spoken(self):
        """8-digit phone in Mandarin spoken."""
        result = format_phone("62345678", "zh", spoken=True)
        assert result == "六二三四，五六七八"

    def test_last4_digits_spoken(self):
        """Last 4 digits spoken."""
        result = format_phone("5678", "yue", spoken=True)
        assert result == "五六七八"

    def test_display_8_digit(self):
        """8-digit display format (grouped 4-4)."""
        result = format_phone("62345678", "yue", spoken=False)
        assert result == "6234 5678"

    def test_display_last4(self):
        """Last 4 digits display format."""
        result = format_phone("5678", "yue", spoken=False)
        assert result == "5678"


class TestFormatRef:
    """Test appointment reference formatting per §6.6 table."""

    def test_246810_yue_spoken(self):
        """6-digit ref in Cantonese spoken (grouped 3-3)."""
        result = format_ref("246810", "yue", spoken=True)
        assert result == "二四六，八一零"

    def test_246810_en_spoken(self):
        """6-digit ref in English spoken."""
        result = format_ref("246810", "en", spoken=True)
        assert result == "two four six，eight one zero"

    def test_246810_zh_spoken(self):
        """6-digit ref in Mandarin spoken."""
        result = format_ref("246810", "zh", spoken=True)
        assert result == "二四六，八一零"

    def test_display_unchanged(self):
        """Display format unchanged."""
        result = format_ref("246810", "yue", spoken=False)
        assert result == "246810"


class TestFormatMoney:
    """Test money formatting per §6.6 table."""

    def test_350_yue_spoken(self):
        """HK$350 in Cantonese spoken."""
        result = format_money(350, "yue", spoken=True)
        assert result == "港幣三百五十元"

    def test_350_en_spoken(self):
        """HK$350 in English spoken."""
        result = format_money(350, "en", spoken=True)
        assert result == "350 Hong Kong dollars"

    def test_350_zh_spoken(self):
        """HK$350 in Mandarin spoken."""
        result = format_money(350, "zh", spoken=True)
        assert result == "港币三百五十元"

    def test_display_format(self):
        """Display format."""
        assert format_money(350, "yue", spoken=False) == "HK$350"
        assert format_money(350, "en", spoken=False) == "HK$350"


class TestNormalizeForTTS:
    """Test markdown and URL removal."""

    def test_remove_markdown_symbols(self):
        """Markdown symbols removed."""
        text = "This is *bold* and `code` with #heading"
        result = normalize_for_tts(text, "en")
        assert "*" not in result
        assert "`" not in result
        assert "#" not in result

    def test_remove_urls(self):
        """URLs removed."""
        text = "Visit https://example.com or www.example.com"
        result = normalize_for_tts(text, "en")
        assert "https" not in result
        assert "www" not in result

    def test_preserve_content(self):
        """Content preserved."""
        text = "診所電話 6234 5678"
        result = normalize_for_tts(text, "yue")
        assert "診所" in result
        assert "6234" in result
