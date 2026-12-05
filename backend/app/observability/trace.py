"""Observability: Trace models per §15."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Span(BaseModel):
    """A traced operation span."""

    name: str
    start_ms: int
    dur_ms: int | None = None
    ok: bool = True
    attrs: dict = Field(default_factory=dict)


class Trace(BaseModel):
    """Full trace for one turn."""

    turn_id: str
    session_id: str
    turn_no: int
    input_mode: Literal["text", "audio", "system"]
    lang: dict = Field(default_factory=dict)  # {asr_spec, asr_reported, user_lang, reply_lang, conflict}
    transcript: str | None = None  # Redacted
    hints_count: int = 0
    hints_used: bool = False
    route: dict | None = None  # {skill, method, score}
    spans: list[Span] = Field(default_factory=list)
    tool_calls: list[dict] = Field(default_factory=list)  # {name, args (redacted), ok, error_code, ms}
    memory: dict = Field(default_factory=dict)  # {hits: [labels], write_scheduled, write_result}
    action: dict | None = None
    metrics: dict[str, int | None] = Field(default_factory=dict)
    tokens: dict[str, int] = Field(default_factory=dict)
    flags: list[str] = Field(default_factory=list)
    error_code: str | None = None
