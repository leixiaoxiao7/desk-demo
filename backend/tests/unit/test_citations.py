"""Tests for citation tracking."""
import pytest

from app.agent.citations import CitationTracker


class TestCitationTracker:
    """Test citation label tracking."""

    def test_issue_sources(self):
        """Issue source citations."""
        tracker = CitationTracker()
        labels = tracker.issue_sources(3)
        assert labels == ["S1", "S2", "S3"]
        assert tracker.is_valid("S1")
        assert tracker.is_valid("S2")
        assert tracker.is_valid("S3")

    def test_issue_memories(self):
        """Issue memory citations."""
        tracker = CitationTracker()
        labels = tracker.issue_memories(2)
        assert labels == ["M1", "M2"]
        assert tracker.is_valid("M1")
        assert tracker.is_valid("M2")

    def test_issue_profile(self):
        """Issue profile citations."""
        tracker = CitationTracker()
        labels = tracker.issue_profile(4)
        assert labels == ["P1", "P2", "P3", "P4"]
        assert tracker.is_valid("P1")
        assert tracker.is_valid("P4")

    def test_mixed_types(self):
        """Different citation types tracked together."""
        tracker = CitationTracker()
        tracker.issue_sources(2)
        tracker.issue_memories(1)
        tracker.issue_profile(2)

        assert tracker.is_valid("S1")
        assert tracker.is_valid("S2")
        assert tracker.is_valid("M1")
        assert tracker.is_valid("P1")
        assert tracker.is_valid("P2")

    def test_not_issued(self):
        """Non-issued labels return False."""
        tracker = CitationTracker()
        tracker.issue_sources(1)

        assert tracker.is_valid("S1")
        assert not tracker.is_valid("S2")
        assert not tracker.is_valid("M1")
        assert not tracker.is_valid("P1")

    def test_get_issued_returns_copy(self):
        """get_issued returns copy of issued set."""
        tracker = CitationTracker()
        tracker.issue_sources(2)

        issued = tracker.get_issued()
        assert "S1" in issued
        assert "S2" in issued

        # Modifying returned set doesn't affect tracker
        issued.add("S3")
        assert not tracker.is_valid("S3")

    def test_zero_count(self):
        """Zero count returns empty list."""
        tracker = CitationTracker()
        labels = tracker.issue_sources(0)
        assert labels == []

    def test_numbering_starts_at_one(self):
        """Citation numbers start at 1, not 0."""
        tracker = CitationTracker()
        labels = tracker.issue_sources(1)
        assert labels == ["S1"]
        assert not tracker.is_valid("S0")
