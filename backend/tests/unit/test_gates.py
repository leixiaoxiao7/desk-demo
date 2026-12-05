"""Tests for sentence gates."""
import pytest

from app.voice.gates import SentenceGates, strip_markers


class TestSentenceGates:
    """Test sentence-level content filters."""

    def test_abstain_first_sentence(self):
        """ABSTAIN marker in first sentence triggers replacement."""
        gates = SentenceGates(set())
        result = gates.check("ABSTAIN", is_first=True)
        assert result.allowed is False
        assert result.reason == "abstain"
        assert result.replacement == "abstain"

    def test_abstain_not_first_sentence(self):
        """ABSTAIN in later sentences passes through."""
        gates = SentenceGates(set())
        result = gates.check("ABSTAIN", is_first=False)
        # No special handling for non-first ABSTAIN
        assert result.allowed is True

    def test_valid_citation(self):
        """Valid citation labels allowed."""
        gates = SentenceGates({"S1", "M2", "P3"})
        result = gates.check("According to [S1], the clinic opens at 9am.", is_first=False)
        assert result.allowed is True

    def test_invalid_citation(self):
        """Invalid citation labels blocked."""
        gates = SentenceGates({"S1"})
        result = gates.check("According to [S2], something.", is_first=False)
        assert result.allowed is False
        assert result.reason == "citation_invalid"

    def test_multiple_valid_citations(self):
        """Multiple valid citations allowed."""
        gates = SentenceGates({"S1", "S2", "M1"})
        result = gates.check("Based on [S1] and [S2], plus [M1].", is_first=False)
        assert result.allowed is True

    def test_overreach_cantonese(self):
        """Overreach claims in Cantonese blocked."""
        gates = SentenceGates(set())

        result = gates.check("已經幫你預約咗。", is_first=False)
        assert result.allowed is False
        assert result.reason == "blocked_claim"

        result = gates.check("已確認。", is_first=False)
        assert result.allowed is False

    def test_overreach_mandarin(self):
        """Overreach claims in Mandarin blocked."""
        gates = SentenceGates(set())

        result = gates.check("已经帮您预约了。", is_first=False)
        assert result.allowed is False
        assert result.reason == "blocked_claim"

    def test_overreach_english(self):
        """Overreach claims in English blocked."""
        gates = SentenceGates(set())

        result = gates.check("I've booked it for you.", is_first=False)
        assert result.allowed is False

        result = gates.check("It's confirmed.", is_first=False)
        assert result.allowed is False

    def test_medical_advice_cantonese(self):
        """Medical advice in Cantonese blocked."""
        gates = SentenceGates(set())

        result = gates.check("你應該食止痛藥。", is_first=False)
        assert result.allowed is False
        assert result.reason == "medical_advice"

    def test_medical_advice_mandarin(self):
        """Medical advice in Mandarin blocked."""
        gates = SentenceGates(set())

        result = gates.check("建议服用阿司匹林。", is_first=False)
        assert result.allowed is False
        assert result.reason == "medical_advice"

    def test_medical_advice_english(self):
        """Medical advice in English blocked."""
        gates = SentenceGates(set())

        result = gates.check("You should take paracetamol.", is_first=False)
        assert result.allowed is False
        assert result.reason == "medical_advice"

        result = gates.check("The dosage is 500mg.", is_first=False)
        assert result.allowed is False

    def test_safe_booking_language(self):
        """Safe booking language allowed."""
        gates = SentenceGates(set())

        # Proposing is OK, claiming done is not
        result = gates.check("我可以幫你預約。", is_first=False)
        assert result.allowed is True

        result = gates.check("I can book that for you.", is_first=False)
        assert result.allowed is True


class TestStripMarkers:
    """Test citation marker stripping for TTS."""

    def test_strip_all_citation_types(self):
        """All citation types removed."""
        text = "According to [S1] and [M2], plus [P3]."
        assert strip_markers(text) == "According to  and , plus ."

    def test_multiple_same_type(self):
        """Multiple citations of same type removed."""
        text = "Sources [S1], [S2], and [S3] say so."
        assert strip_markers(text) == "Sources , , and  say so."

    def test_no_markers(self):
        """Text without markers unchanged."""
        text = "No citations here."
        assert strip_markers(text) == text

    def test_chinese_text_with_markers(self):
        """Chinese text with markers."""
        text = "根據[S1]同[M1]，診所開到六點。"
        assert strip_markers(text) == "根據同，診所開到六點。"
