"""Citation tracking and validation.

Tracks issued citation labels ([S#], [M#], [P#]) for use by sentence gates.
See TECH_PLAN §6.6 gate 2.
"""
from __future__ import annotations


class CitationTracker:
    """Tracks citation labels issued during a turn.

    Citation types:
    - [S#]: Knowledge source citations
    - [M#]: Soft memory citations
    - [P#]: Confirmed profile citations
    """

    def __init__(self) -> None:
        """Initialize empty citation set."""
        self._issued: set[str] = set()

    def issue_sources(self, count: int) -> list[str]:
        """Issue source citation labels.

        Args:
            count: Number of sources

        Returns:
            List of labels ["S1", "S2", ...]
        """
        labels = [f"S{i+1}" for i in range(count)]
        self._issued.update(labels)
        return labels

    def issue_memories(self, count: int) -> list[str]:
        """Issue memory citation labels.

        Args:
            count: Number of memories

        Returns:
            List of labels ["M1", "M2", ...]
        """
        labels = [f"M{i+1}" for i in range(count)]
        self._issued.update(labels)
        return labels

    def issue_profile(self, count: int) -> list[str]:
        """Issue profile citation labels.

        Args:
            count: Number of profile items

        Returns:
            List of labels ["P1", "P2", ...]
        """
        labels = [f"P{i+1}" for i in range(count)]
        self._issued.update(labels)
        return labels

    def get_issued(self) -> set[str]:
        """Get all issued citations for gate validation.

        Returns:
            Set of all issued labels this turn
        """
        return self._issued.copy()

    def is_valid(self, label: str) -> bool:
        """Check if a citation label was issued.

        Args:
            label: Citation label (e.g., "S1", "M2", "P3")

        Returns:
            True if label was issued this turn
        """
        return label in self._issued
