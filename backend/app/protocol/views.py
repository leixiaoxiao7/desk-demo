"""View models for client presentation."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SourceItem(BaseModel):
    """RAG source citation."""

    label: str
    doc_id: str
    title: str
    snippet: str
    score: float


class ActionLine(BaseModel):
    """Display line in ActionCard."""

    label: str
    value: str


class ActionView(BaseModel):
    """Action confirmation card."""

    action_id: str
    version: int
    kind: Literal["book", "reschedule", "cancel", "profile_update", "forget"]
    status: Literal["pending", "executed", "cancelled", "expired", "failed"]
    payload_hash: str
    expires_at: str
    title: str
    lines: list[ActionLine]


class ProfileView(BaseModel):
    """Confirmed patient profile view."""

    patient_id: str | None = None
    preferred_call: str | None = None
    name: str | None = None
    name_en: str | None = None
    family: list[dict] = Field(default_factory=list)  # [{relation, name}]
    consent_memory: bool = False
    lang_pref: str | None = None


class MemoryView(BaseModel):
    """Memory item view."""

    item_id: str
    kind: Literal["profile", "family", "soft"]
    text: str
    created_at: str | None = None


class TurnSummary(BaseModel):
    """Turn summary with metrics and traces."""

    turn_no: int
    turn_id: str
    skill: str | None = None
    route_method: str | None = None
    metrics: dict[str, int | None] = Field(default_factory=dict)
    tokens: dict[str, int] = Field(default_factory=dict)
    cost_usd_est: float | None = None
    flags: list[str] = Field(default_factory=list)
    error_code: str | None = None
    timings: dict[str, float] = Field(default_factory=dict)


def profile_view_from_context(ctx) -> dict | None:
    """Client-facing profile for a PatientContext. Never includes the phone."""
    if not ctx:
        return None
    return {
        "patient_id": getattr(ctx, "patient_id", None),
        "preferred_call": ctx.preferred_call,
        "name": ctx.name_zh,
        "name_en": ctx.name_en,
        "family": [
            {"relation": m.relation, "name": m.name_zh or m.name_en or ""}
            for m in ctx.family
        ],
        "consent_memory": ctx.consent_memory,
        "lang_pref": ctx.lang_pref,
    }
