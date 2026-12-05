"""Tests for ASR hints builder."""
import pytest

from app.voice.hints import build_hints


class MockClinic:
    """Mock clinic for testing."""

    def __init__(self, vocab_list: list[str]):
        self._vocab = vocab_list

    def vocab(self) -> list[str]:
        return self._vocab


class MockPatient:
    """Mock patient context for testing."""

    def __init__(self, hint_names: list[str]):
        self._hints = hint_names

    def hint_names(self) -> list[str]:
        return self._hints


class TestBuildHints:
    """Test phrase hints builder."""

    def test_no_patient(self):
        """Without patient, return only clinic vocab."""
        clinic = MockClinic(["Dr Chan", "Central", "MK"])
        hints = build_hints(clinic, None, 10)
        assert hints == ["Dr Chan", "Central", "MK"]

    def test_with_patient(self):
        """With patient, patient names come first."""
        clinic = MockClinic(["Dr Chan", "Central"])
        patient = MockPatient(["雷瀟瀟", "曾美華"])
        hints = build_hints(clinic, patient, 10)
        assert hints == ["雷瀟瀟", "曾美華", "Dr Chan", "Central"]

    def test_limit_applied(self):
        """Respects limit parameter."""
        clinic = MockClinic(["A", "B", "C", "D"])
        patient = MockPatient(["X", "Y"])
        hints = build_hints(clinic, patient, 3)
        assert len(hints) == 3
        assert hints == ["X", "Y", "A"]  # Patient names prioritized

    def test_deduplication(self):
        """Duplicates removed."""
        clinic = MockClinic(["Dr Chan", "Central", "Dr Chan"])
        patient = MockPatient(["Dr Chan", "曾美華"])
        hints = build_hints(clinic, patient, 10)
        # Dr Chan appears only once (from patient)
        assert hints == ["Dr Chan", "曾美華", "Central"]

    def test_empty_strings_filtered(self):
        """Empty strings not included."""
        clinic = MockClinic(["", "Dr Chan", ""])
        patient = MockPatient(["雷瀟瀟", ""])
        hints = build_hints(clinic, patient, 10)
        assert hints == ["雷瀟瀟", "Dr Chan"]

    def test_zero_limit(self):
        """Zero limit returns empty list."""
        clinic = MockClinic(["Dr Chan"])
        hints = build_hints(clinic, None, 0)
        assert hints == []
