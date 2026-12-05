"""Domain resolvers for doctors, branches, services."""
from __future__ import annotations

import difflib
from typing import Any

from app.domain.clinic import Clinic
from app.protocol.errors import DomainError, ErrorCode


def _normalize_query(text: str) -> str:
    """Normalize query: casefold, remove spaces."""
    return text.casefold().replace(" ", "")


def _strip_doctor_titles(text: str) -> str:
    """Strip doctor titles from the end of the query."""
    normalized = _normalize_query(text)

    # Strip common doctor titles
    for suffix in ["醫生", "医生", "doctor", "dr.", "dr"]:
        suffix_normalized = _normalize_query(suffix)
        if normalized.endswith(suffix_normalized):
            normalized = normalized[:-len(suffix_normalized)]

    return normalized


def resolve_doctor(clinic: Clinic, query: str) -> str:
    """Resolve doctor query to doctor_id.

    Args:
        clinic: Clinic data
        query: User query (doctor name or alias)

    Returns:
        doctor_id

    Raises:
        DomainError: DOCTOR_AMBIGUOUS with candidates, or DOCTOR_NOT_FOUND
    """
    # Normalize the query
    normalized_query = _normalize_query(query)

    # First, check ambiguous_aliases using the original normalized form
    for alias, candidate_ids in clinic.ambiguous_aliases.items():
        if _normalize_query(alias) == normalized_query:
            # Ambiguous match found
            candidates = []
            for doc_id in candidate_ids:
                doctor = clinic.get_doctor(doc_id)
                if doctor:
                    branch = clinic.get_branch(doctor.branch)
                    candidates.append({
                        "id": doctor.id,
                        "name_yue": doctor.name.yue,
                        "name_en": doctor.name.en,
                        "name_zh": doctor.name.zh,
                        "branch": branch.name.en if branch else doctor.branch,
                    })
            raise DomainError(
                ErrorCode.DOCTOR_AMBIGUOUS,
                hint="Please specify which Dr Chan you mean.",
                candidates=candidates,
            )

    # Strip doctor titles for matching
    stripped_query = _strip_doctor_titles(query)

    # Exact match on name or alias
    for doctor in clinic.doctors:
        # Check names
        if (_normalize_query(doctor.name.yue) == stripped_query or
            _normalize_query(doctor.name.en) == stripped_query or
            _normalize_query(doctor.name.zh) == stripped_query):
            return doctor.id

        # Check aliases
        for alias in doctor.aliases:
            if _normalize_query(alias) == stripped_query:
                return doctor.id

    # Fuzzy match
    is_cjk = any('一' <= c <= '鿿' for c in query)
    threshold = 0.6 if is_cjk else 0.75
    min_gap = 0.1

    matches: list[tuple[float, str]] = []

    for doctor in clinic.doctors:
        # Check all names and aliases
        candidates_to_check = [
            doctor.name.yue, doctor.name.en, doctor.name.zh
        ] + doctor.aliases

        for candidate in candidates_to_check:
            candidate_normalized = _normalize_query(candidate)
            # Also try stripping titles from candidate
            candidate_stripped = _strip_doctor_titles(candidate)

            ratio1 = difflib.SequenceMatcher(None, stripped_query, candidate_normalized).ratio()
            ratio2 = difflib.SequenceMatcher(None, stripped_query, candidate_stripped).ratio()
            ratio = max(ratio1, ratio2)

            if ratio >= threshold:
                matches.append((ratio, doctor.id))
                break  # One match per doctor is enough

    if not matches:
        raise DomainError(ErrorCode.DOCTOR_NOT_FOUND)

    # Sort by ratio descending
    matches.sort(reverse=True, key=lambda x: x[0])

    best_ratio = matches[0][0]

    # Check if ambiguous
    if len(matches) > 1:
        second_ratio = matches[1][0]
        if best_ratio - second_ratio < min_gap:
            # Ambiguous fuzzy match
            candidates = []
            # Include all matches with ratio close to best
            for ratio, doc_id in matches:
                if best_ratio - ratio < min_gap:
                    doctor = clinic.get_doctor(doc_id)
                    if doctor:
                        branch = clinic.get_branch(doctor.branch)
                        candidates.append({
                            "id": doctor.id,
                            "name_yue": doctor.name.yue,
                            "name_en": doctor.name.en,
                            "name_zh": doctor.name.zh,
                            "branch": branch.name.en if branch else doctor.branch,
                        })

            raise DomainError(
                ErrorCode.DOCTOR_AMBIGUOUS,
                hint="Please specify which doctor you mean.",
                candidates=candidates,
            )

    return matches[0][1]


def resolve_branch(clinic: Clinic, query: str) -> str:
    """Resolve branch query to branch_id.

    Args:
        clinic: Clinic data
        query: User query (branch name or alias)

    Returns:
        branch_id

    Raises:
        DomainError: BRANCH_NOT_FOUND
    """
    normalized_query = _normalize_query(query)

    # Exact match on name or alias
    for branch in clinic.branches:
        # Check names
        if (_normalize_query(branch.name.yue) == normalized_query or
            _normalize_query(branch.name.en) == normalized_query or
            _normalize_query(branch.name.zh) == normalized_query):
            return branch.id

        # Check aliases
        for alias in branch.aliases:
            if _normalize_query(alias) == normalized_query:
                return branch.id

    raise DomainError(ErrorCode.BRANCH_NOT_FOUND)
