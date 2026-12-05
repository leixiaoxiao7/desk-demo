"""Safety guards for crisis detection.

Pre-LLM gates that catch self-harm and medical emergency keywords.
See TECH_PLAN §14.1.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


# Crisis terms per §14.1 - high recall, substring match after casefold
CRISIS_TERMS = {
    "self_harm": [
        "想死",
        "唔想生存",
        "唔想活",
        "自殺",
        "了結自己",
        "鎅手",
        "跳樓",
        "不想活",
        "自杀",
        "轻生",
        "割腕",
        "跳楼",
        "kill myself",
        "suicide",
        "end my life",
        "want to die",
        "hurt myself",
    ],
    "medical_emergency": [
        "心口好痛",
        "胸口痛",
        "呼吸唔到",
        "唔識郁",
        "昏迷",
        "中風",
        "大量出血",
        "抽筋",
        "胸口疼",
        "呼吸困难",
        "中风",
        "chest pain",
        "can't breathe",
        "cannot breathe",
        "unconscious",
        "stroke",
        "heavy bleeding",
        "seizure",
    ],
}


TEMPLATE_BY_REASON = {
    "self_harm": "safety_self_harm",
    "medical_emergency": "safety_medical_emergency",
}


@dataclass
class CrisisHit:
    """Result of crisis check."""

    reason: Literal["self_harm", "medical_emergency"]
    template: str
    matched_term: str


class SafetyGuard:
    """Pre-LLM safety gates for crisis detection.

    Per §14.1:
    - Checks self-harm first, then medical emergency
    - Uses casefold + substring match (high recall)
    - Misclassifications are acceptable (only creates handoff record)
    - Bypasses LLM entirely when hit
    """

    def __init__(self):
        # Precompute casefolded terms
        self._terms_self_harm = [term.casefold() for term in CRISIS_TERMS["self_harm"]]
        self._terms_medical = [term.casefold() for term in CRISIS_TERMS["medical_emergency"]]

    def check(self, text: str) -> CrisisHit | None:
        """Check text for crisis keywords.

        Args:
            text: User input text

        Returns:
            CrisisHit if any crisis term matches, None otherwise

        Checks self-harm first, then medical emergency per §14.1 ordering.
        """
        text_lower = text.casefold()

        # Check self-harm first
        for term in self._terms_self_harm:
            if term in text_lower:
                return CrisisHit(
                    reason="self_harm",
                    template=TEMPLATE_BY_REASON["self_harm"],
                    matched_term=term,
                )

        # Then check medical emergency
        for term in self._terms_medical:
            if term in text_lower:
                return CrisisHit(
                    reason="medical_emergency",
                    template=TEMPLATE_BY_REASON["medical_emergency"],
                    matched_term=term,
                )

        return None
