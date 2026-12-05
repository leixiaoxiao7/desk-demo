"""Sentence gates: filters for LLM-generated sentences.

Checks sentences for ABSTAIN, invalid citations, overreach claims, and medical advice.
See TECH_PLAN §6.6.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class GateResult:
    """Result of gate check.

    allowed: Whether sentence should be synthesized
    reason: Reason for blocking (None if allowed)
    replacement: Template key to play instead (for ABSTAIN)
    """

    allowed: bool
    reason: str | None = None
    replacement: str | None = None


class SentenceGates:
    """Sentence-level content filters.

    Gates are checked in order per §6.6:
    1. ABSTAIN marker
    2. Invalid citation labels
    3. Overreach claims (booking done/confirmed)
    4. Medical advice patterns
    """

    # Overreach patterns: claiming actions are done
    _OVERREACH_PATTERNS = [
        # Cantonese
        r"已經.*預約咗",
        r"已經.*幫.*預約",
        r"已經.*book",
        r"已確認",
        r"已經.*取消",
        r"已經.*改好",
        # Mandarin
        r"已经.*预约",
        r"已经.*帮.*预约",
        r"已确认",
        r"已经.*取消",
        # English
        r"I'?ve booked",
        r"I'?ve confirmed",
        r"I'?ve cancelled",
        r"[Ii]t'?s confirmed",
        r"[Ii]t'?s booked",
    ]

    # Medical advice patterns
    _MEDICAL_PATTERNS = [
        # Cantonese
        r"你應該食",
        r"建議.*食",
        r"劑量",
        # Mandarin
        r"建议.*服用",
        r"你应该.*吃",
        r"应该.*服用",
        # English
        r"you should take",
        r"I recommend taking",
        r"dosage",
        r"mg|ml",  # Units suggesting medication
    ]

    def __init__(self, issued_citations: set[str]) -> None:
        """Initialize gates with valid citation labels.

        Args:
            issued_citations: Set of citations issued this turn (e.g., {"S1", "M2", "P3"})
        """
        self._issued = issued_citations
        self._compile_patterns()

    def _compile_patterns(self) -> None:
        """Compile regex patterns for performance."""
        self._overreach_re = re.compile(
            "|".join(f"({p})" for p in self._OVERREACH_PATTERNS), re.IGNORECASE
        )
        self._medical_re = re.compile(
            "|".join(f"({p})" for p in self._MEDICAL_PATTERNS), re.IGNORECASE
        )

    def check(self, sentence: str, is_first: bool) -> GateResult:
        """Check sentence through all gates.

        Args:
            sentence: Sentence to check
            is_first: True if this is the first sentence of the turn

        Returns:
            GateResult indicating whether to allow sentence
        """
        # Gate 1: ABSTAIN marker (first sentence only)
        if is_first and sentence.strip().startswith("ABSTAIN"):
            return GateResult(
                allowed=False, reason="abstain", replacement="abstain"
            )

        # Gate 2: Invalid citations
        # Find all citation references [S#], [M#], [P#]
        citations = re.findall(r"\[(S|M|P)(\d+)\]", sentence)
        for label_type, num in citations:
            label = f"{label_type}{num}"
            if label not in self._issued:
                # Remove invalid citation and continue
                logger.info("gate blocked: citation_invalid %r", sentence[:80])
                return GateResult(
                    allowed=False, reason="citation_invalid"
                )

        # Gate 3: Overreach claims
        if self._overreach_re.search(sentence):
            logger.info("gate blocked: blocked_claim %r", sentence[:80])
            return GateResult(
                allowed=False, reason="blocked_claim"
            )

        # Gate 4: Medical advice
        if self._medical_re.search(sentence):
            logger.info("gate blocked: medical_advice %r", sentence[:80])
            return GateResult(
                allowed=False, reason="medical_advice"
            )

        return GateResult(allowed=True)


def strip_markers(text: str) -> str:
    """Remove citation markers for TTS (keep them for display).

    Removes [S#], [M#], [P#] labels from text before TTS.
    Display text retains these for frontend rendering.
    """
    return re.sub(r"\[(S|M|P)\d+\]", "", text)
