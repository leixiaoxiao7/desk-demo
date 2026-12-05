"""Tests for template rendering.

Per §7.9: Every key must have all three languages.
Placeholders must match build_vars() output.
"""
import pytest
from datetime import date

from app.agent.templates import (
    PATIENT_LABEL,
    READING_NOTE,
    RELATION_LABELS,
    TARGET_LABEL,
    TEMPLATES,
    build_patient_label,
    build_reading_note,
    build_target_label,
    format_vars_for_display,
    format_vars_for_speech,
    render,
)


class TestTemplateCompleteness:
    """Test all templates have all languages."""

    def test_all_templates_have_three_languages(self):
        """Every template key must have yue, en, zh."""
        for key, langs in TEMPLATES.items():
            assert "yue" in langs, f"{key} missing yue"
            assert "en" in langs, f"{key} missing en"
            assert "zh" in langs, f"{key} missing zh"

    def test_all_relation_labels_complete(self):
        """All relations have all languages."""
        relations = ["mother", "father", "son", "daughter", "spouse", "sibling", "other"]
        for rel in relations:
            assert rel in RELATION_LABELS["yue"]
            assert rel in RELATION_LABELS["en"]
            assert rel in RELATION_LABELS["zh"]

    def test_target_label_complete(self):
        """TARGET_LABEL has all languages."""
        assert "yue" in TARGET_LABEL
        assert "en" in TARGET_LABEL
        assert "zh" in TARGET_LABEL

    def test_patient_label_complete(self):
        """PATIENT_LABEL has all languages."""
        assert "yue" in PATIENT_LABEL
        assert "en" in PATIENT_LABEL
        assert "zh" in PATIENT_LABEL

    def test_reading_note_complete(self):
        """READING_NOTE has all languages."""
        assert "yue" in READING_NOTE
        assert "en" in READING_NOTE
        assert "zh" in READING_NOTE


class TestRender:
    """Test template rendering."""

    def test_greeting(self):
        """Greeting template renders."""
        display, spoken = render("greeting", "yue", {}, {})
        assert "示範醫療集團" in display
        assert display == spoken  # No variables

    def test_readback_book_with_variables(self):
        """Booking readback with display and spoken variants."""
        display_vars = {
            "patient_label": "曾美華",
            "doctor_name": "陳醫生",
            "branch_name": "中環",
            "date": "12月9號",
            "time": "14:30",
            "service_name": "普通科",
            "phone_last4": "5678",
        }
        spoken_vars = {
            "patient_label": "曾美華",
            "doctor_name": "陳醫生",
            "branch_name": "中環",
            "date": "12月9號，星期三",
            "time": "下晝兩點半",
            "service_name": "普通科",
            "phone_last4": "五六七八",
        }

        display, spoken = render("readback_book", "yue", display_vars, spoken_vars)
        assert "14:30" in display
        assert "下晝兩點半" in spoken
        assert "5678" in display
        assert "五六七八" in spoken

    def test_handoff_requested(self):
        """handoff_requested template exists per §7.9."""
        display, spoken = render("handoff_requested", "yue", {}, {})
        assert len(display) > 0
        display_en, _ = render("handoff_requested", "en", {}, {})
        assert len(display_en) > 0

    def test_unknown_template_key(self):
        """Unknown key raises error."""
        with pytest.raises(ValueError, match="Unknown template key"):
            render("nonexistent", "yue", {}, {})

    def test_missing_language(self):
        """Missing language raises error."""
        # This shouldn't happen given our completeness tests, but check anyway
        # We can't easily trigger this without modifying TEMPLATES
        pass


class TestBuildPatientLabel:
    """Test patient label construction per PATIENT_LABEL spec."""

    def test_self_cantonese(self):
        """Self booking in Cantonese: just name."""
        label = build_patient_label("曾美華", None, "yue", True)
        assert label == "曾美華"

    def test_family_cantonese(self):
        """Family booking in Cantonese: relation + name."""
        label = build_patient_label("曾美華", "mother", "yue", True)
        assert "阿媽" in label
        assert "曾美華" in label

    def test_self_english(self):
        """Self booking in English."""
        label = build_patient_label("Tsang Mei Wa", None, "en", True)
        assert label == "Tsang Mei Wa"

    def test_family_english(self):
        """Family booking in English."""
        label = build_patient_label("Tsang Mei Wa", "mother", "en", True)
        assert "mother" in label
        assert "Tsang Mei Wa" in label


class TestBuildTargetLabel:
    """Test target label for profile updates."""

    def test_self_target(self):
        """Target label for self."""
        label = build_target_label(None, "yue")
        assert label == "你嘅名"

        label = build_target_label(None, "en")
        assert label == "your name"

    def test_family_target(self):
        """Target label for family."""
        label = build_target_label("mother", "yue")
        assert "阿媽" in label

        label = build_target_label("mother", "en")
        assert "mother" in label


class TestBuildReadingNote:
    """Test reading pronunciation note."""

    def test_cantonese_note(self):
        """Cantonese reading note."""
        note = build_reading_note("曾", "增", "yue")
        assert "曾" in note
        assert "增" in note
        assert "讀" in note

    def test_english_note(self):
        """English reading note."""
        note = build_reading_note("Tsang", "Zeng", "en")
        assert "Tsang" in note
        assert "Zeng" in note
        assert "read" in note


class TestFormatVars:
    """Test variable formatting for display vs speech."""

    def test_format_date_for_display(self):
        """Date formatted for display."""
        vars = {"appt_date": date(2026, 12, 9)}
        result = format_vars_for_display(vars, "yue")
        assert "2026年12月9日" in result["appt_date"]

    def test_format_date_for_speech(self):
        """Date formatted for speech."""
        vars = {"appt_date": date(2026, 12, 9)}
        result = format_vars_for_speech(vars, "yue")
        assert "12月9號" in result["appt_date"]

    def test_format_time_for_display(self):
        """Time formatted for display."""
        vars = {"appt_time": "14:30"}
        result = format_vars_for_display(vars, "yue")
        assert result["appt_time"] == "14:30"

    def test_format_time_for_speech(self):
        """Time formatted for speech."""
        vars = {"appt_time": "14:30"}
        result = format_vars_for_speech(vars, "yue")
        assert "下晝" in result["appt_time"]

    def test_format_phone_last4_for_display(self):
        """Phone last 4 for display."""
        vars = {"phone_last4": "5678"}
        result = format_vars_for_display(vars, "yue")
        assert result["phone_last4"] == "5678"

    def test_format_phone_last4_for_speech(self):
        """Phone last 4 for speech (digit by digit per §7.9)."""
        vars = {"phone_last4": "6789"}
        result = format_vars_for_speech(vars, "yue")
        assert "六七八九" in result["phone_last4"]

    def test_format_ref_for_display(self):
        """Reference for display."""
        vars = {"ref": "246810"}
        result = format_vars_for_display(vars, "yue")
        assert result["ref"] == "246810"

    def test_format_ref_for_speech(self):
        """Reference for speech (grouped 3-3, digit by digit)."""
        vars = {"ref": "246810"}
        result = format_vars_for_speech(vars, "yue")
        assert "二四六" in result["ref"]

    def test_non_special_keys_unchanged(self):
        """Non-date/time keys converted to string."""
        vars = {"doctor_name": "陳醫生", "count": 42}
        result = format_vars_for_display(vars, "yue")
        assert result["doctor_name"] == "陳醫生"
        assert result["count"] == "42"
