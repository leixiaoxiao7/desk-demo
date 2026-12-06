"""Error codes and domain errors."""
from __future__ import annotations

from typing import Any


class ErrorCode:
    """Error code constants."""

    # Session and protocol
    BAD_EVENT = "BAD_EVENT"
    UNKNOWN_EVENT_TYPE = "UNKNOWN_EVENT_TYPE"
    HELLO_REQUIRED = "HELLO_REQUIRED"
    NOT_RECORDING = "NOT_RECORDING"
    AUDIO_TOO_LONG = "AUDIO_TOO_LONG"
    TEXT_TOO_LONG = "TEXT_TOO_LONG"
    RATE_LIMITED = "RATE_LIMITED"
    SESSION_ENDED = "SESSION_ENDED"
    INTERNAL = "INTERNAL"

    # Providers
    ASR_FAILED = "ASR_FAILED"
    ASR_EMPTY = "ASR_EMPTY"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_FAILED = "LLM_FAILED"
    TTS_FAILED = "TTS_FAILED"
    EMBED_FAILED = "EMBED_FAILED"

    # Tools
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    TOOL_ARGS_INVALID = "TOOL_ARGS_INVALID"
    TOOL_FAILED = "TOOL_FAILED"
    ONE_ACTION_PER_TURN = "ONE_ACTION_PER_TURN"
    IDENTITY_REQUIRED = "IDENTITY_REQUIRED"
    SLOT_NOT_OFFERED = "SLOT_NOT_OFFERED"

    # Domain
    DOCTOR_NOT_FOUND = "DOCTOR_NOT_FOUND"
    DOCTOR_AMBIGUOUS = "DOCTOR_AMBIGUOUS"
    BRANCH_NOT_FOUND = "BRANCH_NOT_FOUND"
    SERVICE_NOT_OFFERED = "SERVICE_NOT_OFFERED"
    DATE_OUT_OF_RANGE = "DATE_OUT_OF_RANGE"
    CLINIC_CLOSED = "CLINIC_CLOSED"
    SLOT_NOT_AVAILABLE = "SLOT_NOT_AVAILABLE"
    SLOT_TAKEN = "SLOT_TAKEN"
    PHONE_INVALID = "PHONE_INVALID"
    REF_INVALID = "REF_INVALID"
    NAME_INVALID = "NAME_INVALID"
    NAME_SPELLING_UNCLEAR = "NAME_SPELLING_UNCLEAR"
    APPOINTMENT_NOT_FOUND = "APPOINTMENT_NOT_FOUND"
    CANCEL_TOO_LATE = "CANCEL_TOO_LATE"
    PATIENT_NOT_FOUND = "PATIENT_NOT_FOUND"
    FAMILY_MEMBER_NOT_FOUND = "FAMILY_MEMBER_NOT_FOUND"
    FAMILY_MEMBER_AMBIGUOUS = "FAMILY_MEMBER_AMBIGUOUS"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"

    # Memory
    MEMORY_UNAVAILABLE = "MEMORY_UNAVAILABLE"
    MEMORY_NOT_FOUND = "MEMORY_NOT_FOUND"

    # Actions
    ACTION_NOT_FOUND = "ACTION_NOT_FOUND"
    ACTION_VERSION_STALE = "ACTION_VERSION_STALE"
    ACTION_EXPIRED = "ACTION_EXPIRED"
    ACTION_NOT_PENDING = "ACTION_NOT_PENDING"


class DomainError(Exception):
    """Domain-level error with structured fields for tools."""

    def __init__(
        self,
        code: str,
        message: str = "",
        hint: str = "",
        candidates: list[dict[str, Any]] | None = None,
        retryable: bool = False,
    ):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.hint = hint
        self.candidates = candidates or []
        self.retryable = retryable


class ProviderError(Exception):
    """Provider-level error (ASR, LLM, TTS, embedder)."""

    def __init__(self, code: str, message: str = "", retryable: bool = False):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.retryable = retryable
