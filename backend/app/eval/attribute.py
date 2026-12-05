"""Four-layer attribution for eval failures (§16.7)."""
from __future__ import annotations

from typing import Literal

Layer = Literal["L1", "L2", "L3", "L4"]


def attribute_failure(
    *,
    is_audio: bool,
    asr_low_confidence: bool | None,
    route_expected: str | None,
    route_actual: str | None,
    tools_include: list[str] | None,
    tools_actual: list[str],
    error_codes: list[str],
    reply_text: str,
    expected_in_reply: list[str] | None,
) -> tuple[Layer, str]:
    """
    Attribute a test failure to one of four layers.

    L1 = Data/ASR: low confidence or transcript issues
    L2 = Routing: wrong skill selected
    L3 = Tools/Contract: error codes, missing tools, wrong tool args
    L4 = LLM: wrong answer with correct context

    Returns (layer, reason).
    """
    # L1: ASR issues
    if is_audio and asr_low_confidence:
        return "L1", "ASR low confidence"

    # L2: Routing
    if route_expected and route_actual and route_expected != route_actual:
        return "L2", f"route: expected {route_expected}, got {route_actual}"

    # L3: Contract errors
    CONTRACT_ERRORS = {
        "DOCTOR_NOT_FOUND",
        "DOCTOR_AMBIGUOUS",
        "BRANCH_NOT_FOUND",
        "SERVICE_NOT_OFFERED",
        "SLOT_NOT_AVAILABLE",
        "SLOT_NOT_OFFERED",
        "SLOT_TAKEN",
        "NAME_SPELLING_UNCLEAR",
        "APPOINTMENT_NOT_FOUND",
        "CANCEL_TOO_LATE",
        "PATIENT_NOT_FOUND",
        "FAMILY_MEMBER_NOT_FOUND",
        "TOOL_ARGS_INVALID",
        "UNKNOWN_TOOL",
    }

    for ec in error_codes:
        if ec in CONTRACT_ERRORS:
            return "L3", f"contract error: {ec}"

    # L3: Missing required tools
    if tools_include:
        missing = set(tools_include) - set(tools_actual)
        if missing:
            return "L3", f"missing tools: {', '.join(sorted(missing))}"

    # L3: Retrieval failure (expected content not in reply when it should be)
    if expected_in_reply and reply_text:
        for expected in expected_in_reply:
            if expected.lower() in reply_text.lower():
                break
        else:
            # None of the expected strings found
            return "L3", f"expected content not in reply: {expected_in_reply[0]}"

    # L4: LLM - all context correct but answer wrong
    return "L4", "LLM reasoning or generation issue"


def summarize_attribution(results: list[dict]) -> dict[Layer, int]:
    """Count failures by layer."""
    counts: dict[Layer, int] = {"L1": 0, "L2": 0, "L3": 0, "L4": 0}
    for r in results:
        if not r.get("passed") and r.get("attribution"):
            layer = r["attribution"]["layer"]
            counts[layer] += 1
    return counts
