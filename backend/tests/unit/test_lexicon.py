"""Tests for pronunciation lexicon.

Per §6.6: 「曾家明」 must be substituted; 「曾經」 must NOT be substituted.
"""
import pytest

from app.voice.lexicon import Lexicon


class MockClinic:
    """Mock clinic with TTS aliases."""

    def tts_aliases(self, lang):
        if lang == "yue":
            return {"曾家明醫生": "增家明醫生"}
        return {}


class MockPatient:
    """Mock patient with reading aliases."""

    def reading_aliases(self, lang):
        if lang == "yue":
            return {"曾美華": "增美華"}
        return {}


class TestLexicon:
    """Test pronunciation lexicon."""

    def test_full_name_substitution(self):
        """Full name keys are substituted."""
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        # 曾家明 → 增家明 (full name match)
        result = lexicon.apply("你可以見曾家明醫生。", "yue")
        assert "增家明醫生" in result
        assert "曾家明醫生" not in result

    def test_common_word_not_substituted(self):
        """Common words containing same character NOT substituted.

        Per card requirement: 「曾經」 must NOT be substituted.
        Only full-name keys are matched.
        """
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        # 曾經 should NOT become 增經
        result = lexicon.apply("我曾經去過中環。", "yue")
        assert "曾經" in result
        assert "增經" not in result

    def test_patient_name_substitution(self):
        """Patient names from profile substituted."""
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        # 曾美華 → 增美華
        result = lexicon.apply("幫曾美華預約。", "yue")
        assert "增美華" in result

    def test_no_patient(self):
        """Works without patient context."""
        clinic = MockClinic()
        lexicon = Lexicon.build(clinic, None)

        result = lexicon.apply("見曾家明醫生。", "yue")
        assert "增家明醫生" in result

    def test_longest_match_first(self):
        """Longest keys matched first."""
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        # Both 曾家明醫生 and 曾美華 contain 曾, but we match complete names
        text = "曾家明醫生和曾美華。"
        result = lexicon.apply(text, "yue")
        assert "增家明醫生" in result
        assert "增美華" in result

    def test_multiple_occurrences(self):
        """All occurrences replaced."""
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        text = "曾美華同曾美華。"
        result = lexicon.apply(text, "yue")
        assert result.count("增美華") == 2
        assert "曾美華" not in result

    def test_no_entries_for_language(self):
        """No entries for language returns unchanged."""
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        # English has no entries
        result = lexicon.apply("Dr Tsang", "en")
        assert result == "Dr Tsang"

    def test_display_text_unchanged(self):
        """Lexicon only affects spoken text, not display.

        This is enforced by caller (SpeechOutput), but lexicon
        applies substitutions faithfully.
        """
        clinic = MockClinic()
        patient = MockPatient()
        lexicon = Lexicon.build(clinic, patient)

        # When called for spoken text
        spoken = lexicon.apply("曾美華", "yue")
        assert spoken == "增美華"

        # Display text should not go through lexicon
        # (but if it did, it would still substitute)
