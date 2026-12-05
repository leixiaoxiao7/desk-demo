"""Agent graph state per §7.3."""
from __future__ import annotations

from typing import Literal, TypedDict

from pydantic import BaseModel

# Runtime imports: LangGraph resolves GraphState type hints at runtime
# (get_type_hints), so TYPE_CHECKING-only forward refs raise NameError.
from app.memory.profile_store import PatientContext
from app.memory.soft import MemoryHit
from app.protocol.events import Lang
from app.protocol.views import ActionView
from app.providers.base import Message, ToolCall


class Terminal(BaseModel):
    """Terminal state for finalize node."""

    template: str
    vars: dict[str, str] = {}
    action_id: str | None = None


class GraphState(TypedDict, total=False):
    """State passed between graph nodes.

    Runtime objects (TurnContext, Deps) go in config["configurable"],
    not in state.
    """

    # Input
    user_text: str
    user_lang: "Lang"
    reply_lang: "Lang"
    asr_low_confidence: bool

    # Context loaded at start
    patient: "PatientContext | None"
    memories: list["MemoryHit"]
    pending: "ActionView | None"

    # Routing
    skill: str
    route_method: Literal["pending", "rule", "sticky", "embedding", "llm", "fallback"]
    route_score: float | None

    # Agent execution
    messages: list["Message"]
    round_no: int
    last_calls: list["ToolCall"]

    # Termination
    terminal: Terminal | None
