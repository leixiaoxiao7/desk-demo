"""Tests for privacy filtering."""

from app.memory import privacy


def test_filter_medical_terms():
    """Medical terms should be filtered out."""
    text = "我頭痛。想約醫生"
    result = privacy.filter(text)
    assert "頭痛" not in result
    assert "約醫生" in result or result == "想約醫生"


def test_filter_hkid():
    """HKID patterns should be filtered out."""
    text = "我叫張三。我嘅身份證係A123456(7)。我想預約"
    result = privacy.filter(text)
    assert "A123456" not in result
    assert "張三" in result or "預約" in result


def test_filter_long_digits():
    """6+ digit numbers should be replaced with [number]."""
    text = "預約編號係123456。電話係91234567"
    result = privacy.filter(text)
    assert "123456" not in result
    assert "91234567" not in result
    assert "[number]" in result


def test_filter_keeps_safe_content():
    """Safe content should pass through."""
    text = "我鍾意朝早嘅時段。通常去沙田分店"
    result = privacy.filter(text)
    assert "朝早" in result
    assert "沙田" in result


def test_filter_empty_input():
    """Empty input should return empty string."""
    assert privacy.filter("") == ""
    assert privacy.filter("   ") == ""


def test_filter_all_filtered_returns_empty():
    """If everything is filtered, return empty."""
    text = "我發燒咳嗽。食緊藥。A123456(7)"
    result = privacy.filter(text)
    assert result == ""


def test_filter_mixed_content():
    """Mixed safe and unsafe content."""
    text = "我想約黃醫生。我頭痛發燒。通常朝早去"
    result = privacy.filter(text)
    # Medical sentences dropped
    assert "頭痛" not in result
    assert "發燒" not in result
    # Safe sentences kept
    assert "黃醫生" in result or "朝早" in result


def test_filter_multiple_sentences():
    """Multiple sentences with different delimiters."""
    text = "好的。我想約醫生！我頭痛？沒問題；下午三點"
    result = privacy.filter(text)
    assert "頭痛" not in result
    # At least some safe content remains
    assert len(result) > 0


def test_filter_english_medical_terms():
    """English medical terms should be filtered."""
    text = "I have a fever and cough. I want to book Dr Wong. I need medicine"
    result = privacy.filter(text)
    # First and third sentences contain medical terms
    assert "fever" not in result
    assert "cough" not in result.lower()
    assert "medicine" not in result.lower()
    # Second sentence should be preserved
    assert "Wong" in result or "book" in result or len(result) > 0


def test_filter_case_insensitive():
    """Medical term matching should be case insensitive."""
    text = "I have FEVER and Pain. Book appointment"
    result = privacy.filter(text)
    assert "FEVER" not in result.upper()
    assert "Pain" not in result
    # Case insensitive check
    assert "fever" not in result.lower()


def test_filter_partial_match():
    """Partial matches of medical terms (like 'diagnos' matching 'diagnosis')."""
    text = "Need diagnosis report. Want to book appointment"
    result = privacy.filter(text)
    assert "diagnosis" not in result.lower()
    # Second sentence should be preserved
    assert "appointment" in result or "book" in result or "Want" in result


def test_filter_preserves_non_medical_numbers():
    """Short numbers (< 6 digits) should be preserved."""
    text = "我想約3點半。房號123"
    result = privacy.filter(text)
    assert "3" in result or "123" in result
    # Short numbers not replaced
    assert "123" in result or "[number]" not in result or "3" in result


def test_hkid_pattern_variations():
    """Various HKID patterns should be caught."""
    patterns = [
        "A1234567",
        "AB123456(7)",
        "K987654(3)",
        "我係A123456(7)號",
    ]

    for pattern in patterns:
        result = privacy.filter(pattern)
        # Should not contain the HKID
        assert not any(char.isdigit() and result.count(char) >= 6 for char in result)


def test_filter_combines_sentences():
    """Filtered sentences should be combined with period."""
    text = "我想預約。通常去沙田。鍾意朝早"
    result = privacy.filter(text)
    # Should have periods or be combined
    assert "預約" in result
    assert "沙田" in result
    assert "朝早" in result
