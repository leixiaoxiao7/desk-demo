"""ASR phrase hints builder.

Generates dynamic phrase hints from patient context and static clinic vocabulary.
See TECH_PLAN §6.4 L2.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Protocol

    class Clinic(Protocol):
        def vocab(self) -> list[str]:
            """Return static vocabulary: doctors, branches, services, group name."""
            ...

    class PatientContext(Protocol):
        def hint_names(self) -> list[str]:
            """Return names from confirmed profile: self, family, frequent doctors."""
            ...


def build_hints(
    clinic: Clinic, patient: PatientContext | None, limit: int
) -> list[str]:
    """Build ASR phrase hints prioritizing patient-specific names.

    Args:
        clinic: Clinic vocabulary provider
        patient: Patient context (None if caller not identified)
        limit: Maximum hints to return (provider-specific limit)

    Returns:
        List of unique phrases, patient names first, up to limit

    Dynamic hints (patient-specific) are prioritized over static clinic vocabulary.
    """
    dynamic: list[str] = []
    if patient:
        dynamic += patient.hint_names()

    static = clinic.vocab()

    seen: set[str] = set()
    out: list[str] = []

    for phrase in dynamic + static:
        if phrase and phrase not in seen:
            seen.add(phrase)
            out.append(phrase)

    return out[:limit]
