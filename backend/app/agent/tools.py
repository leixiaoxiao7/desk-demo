"""Tool definitions, dispatch, and terminal decision logic.

Implements tool parameter models, TOOL_REGISTRY, dispatch_tools with all 9 rules,
and decide_terminal per TECH_PLAN §7.7.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.protocol.events import Lang


# ====================
# Parameter Models (§7.7)
# ====================

Relation = Literal["mother", "father", "son", "daughter", "spouse", "sibling", "other"]
ServiceId = Literal["gp", "child", "flu_vaccine", "body_check"]


class SearchKnowledgeArgs(BaseModel):
    """Args for search_knowledge tool."""

    model_config = {"extra": "forbid"}

    query: str = Field(min_length=1, max_length=200)


class FindSlotsArgs(BaseModel):
    """Args for find_available_slots tool."""

    model_config = {"extra": "forbid"}

    doctor: str | None = None
    branches: list[str] | None = Field(default=None, max_length=3)
    date: str | None = None  # YYYY-MM-DD
    at_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    part_of_day: Literal["morning", "afternoon", "any"] = "any"
    service_id: ServiceId | None = None
    doctor_language: Lang | None = None
    earliest: bool = False


class IdentifyPatientArgs(BaseModel):
    """Args for identify_patient tool."""

    model_config = {"extra": "forbid"}

    phone: str
    surname: str = Field(min_length=1, max_length=20)


class ListMyAppointmentsArgs(BaseModel):
    """Args for list_my_appointments tool."""

    model_config = {"extra": "forbid"}

    include_family: bool = True


class GetAppointmentArgs(BaseModel):
    """Args for get_appointment tool."""

    model_config = {"extra": "forbid"}

    ref: str
    phone: str


class ProposeBookingArgs(BaseModel):
    """Args for propose_booking tool."""

    model_config = {"extra": "forbid"}

    doctor: str
    slot_start: str  # YYYY-MM-DDTHH:MM
    service_id: ServiceId
    for_whom: Literal["self", "family", "other"] = "self"
    relation: Relation | None = None
    patient_name: str | None = None
    phone: str | None = None


class ProposeRescheduleArgs(BaseModel):
    """Args for propose_reschedule tool."""

    model_config = {"extra": "forbid"}

    ref: str
    new_slot_start: str
    doctor: str | None = None
    phone: str | None = None


class ProposeCancellationArgs(BaseModel):
    """Args for propose_cancellation tool."""

    model_config = {"extra": "forbid"}

    ref: str
    phone: str | None = None


class ProposeProfileUpdateArgs(BaseModel):
    """Args for propose_profile_update tool."""

    model_config = {"extra": "forbid"}

    target: Literal["self", "family"]
    relation: Relation | None = None
    name_heard: str = Field(min_length=1, max_length=40)
    spelling_explanation: str | None = Field(default=None, max_length=200)
    reading_explanation: str | None = Field(default=None, max_length=100)
    name_en: str | None = Field(default=None, max_length=60)
    preferred_call: str | None = Field(default=None, max_length=20)
    phone: str | None = None
    consent_memory: bool | None = None


class RecallMemoryArgs(BaseModel):
    """Args for recall_memory tool."""

    model_config = {"extra": "forbid"}

    query: str = Field(min_length=1, max_length=200)


class ProposeForgetArgs(BaseModel):
    """Args for propose_forget tool."""

    model_config = {"extra": "forbid"}

    label: str = Field(pattern=r"^[PM]\d{1,2}$")


class DeclineArgs(BaseModel):
    """Args for decline tool."""

    model_config = {"extra": "forbid"}

    reason: Literal["medical_advice", "out_of_scope"]


# ====================
# Tool Registry
# ====================

# Map tool names to their argument models
TOOL_ARGS_MAP = {
    "search_knowledge": SearchKnowledgeArgs,
    "find_available_slots": FindSlotsArgs,
    "identify_patient": IdentifyPatientArgs,
    "list_my_appointments": ListMyAppointmentsArgs,
    "get_appointment": GetAppointmentArgs,
    "propose_booking": ProposeBookingArgs,
    "propose_reschedule": ProposeRescheduleArgs,
    "propose_cancellation": ProposeCancellationArgs,
    "propose_profile_update": ProposeProfileUpdateArgs,
    "recall_memory": RecallMemoryArgs,
    "propose_forget": ProposeForgetArgs,
    "decline": DeclineArgs,
}

# Tool registry - set of all valid tool names
TOOL_REGISTRY = set(TOOL_ARGS_MAP.keys())


# ====================
# Terminal Decision (§7.7)
# ====================


def readback_key(kind: str, data: dict) -> str:
    """Map action kind to readback template key per §10.6.

    Args:
        kind: Action kind (book, reschedule, cancel, profile_update, forget)
        data: Action data (needs spelling_note for profile_update)

    Returns:
        Template key for readback
    """
    if kind == "book":
        return "readback_book"
    elif kind == "reschedule":
        return "readback_reschedule"
    elif kind == "cancel":
        return "readback_cancel"
    elif kind == "profile_update":
        # Has spelling_note -> full readback, else plain
        if data.get("spelling_note"):
            return "readback_profile"
        else:
            return "readback_profile_plain"
    elif kind == "forget":
        return "readback_forget"
    else:
        # Fallback for unknown kinds
        return f"readback_{kind}"


def decide_terminal(results: list[dict]) -> dict | None:
    """Decide if tool results should terminate the turn per §7.7.

    Args:
        results: List of ToolResult dicts with keys: tool, ok, data, error_code

    Returns:
        Terminal dict with template and optionally action_id, or None

    Per §7.7 decide_terminal:
    1. Check for decline tool
    2. Check for propose_* tools
    3. Check for search_knowledge with all empty results
    4. Check for recall_memory with all empty results
    5. Otherwise return None (let model handle errors)
    """
    # 1. Check for decline (priority 1)
    for r in results:
        if r["tool"] == "decline" and r["ok"]:
            reason = r["data"].get("reason", "out_of_scope")
            return {"template": f"decline_{reason}"}

    # 2. Check for propose_* tools (priority 2)
    for r in results:
        if r["tool"].startswith("propose_") and r["ok"]:
            kind = r["data"].get("kind")
            action_id = r["data"].get("action_id")
            template = readback_key(kind, r["data"])
            return {"template": template, "action_id": action_id}

    # 3. Check for search_knowledge with all empty sources
    tools_used = {r["tool"] for r in results}
    if tools_used == {"search_knowledge"}:
        if all(r["ok"] and not r["data"].get("sources") for r in results):
            return {"template": "abstain"}

    # 4. Check for recall_memory with all empty items
    if tools_used == {"recall_memory"}:
        if all(r["ok"] and not r["data"].get("items") for r in results):
            return {"template": "memory_none"}

    # 5. No terminal condition - let model handle
    return None


# ====================
# Validation Helpers
# ====================


def validate_at_time_requires_date(args: FindSlotsArgs) -> str | None:
    """Validate that at_time requires date per §7.7 and DEV_STEPS.

    Returns:
        Error message if invalid, None if valid
    """
    if args.at_time is not None and args.date is None:
        return "at_time requires date to be specified"
    return None


# ====================
# Tool Registry
# ====================


class ToolRegistry:
    """Registry for tool implementations.

    Maps tool names to implementations and provides ToolSpec for LLM.
    """

    def __init__(self, **services):
        """Initialize tool registry with service dependencies.

        Args:
            **services: Service instances (profile_store, action_service, repo, clinic_data, etc.)
        """
        self._services = services
        self._tools = {
            "search_knowledge": self._search_knowledge,
            "find_available_slots": self._find_available_slots,
            "identify_patient": self._identify_patient,
            "list_my_appointments": self._list_my_appointments,
            "get_appointment": self._get_appointment,
            "propose_booking": self._propose_booking,
            "propose_reschedule": self._propose_reschedule,
            "propose_cancellation": self._propose_cancellation,
            "propose_profile_update": self._propose_profile_update,
            "recall_memory": self._recall_memory,
            "propose_forget": self._propose_forget,
            "decline": self._decline,
        }

    def get_impl(self, name: str):
        """Get tool implementation callable.

        Args:
            name: Tool name

        Returns:
            Async callable(args: dict, turn, deps) -> dict
        """
        return self._tools.get(name)

    def get_spec(self, name: str) -> "ToolSpec":
        """Get ToolSpec for LLM.

        Args:
            name: Tool name

        Returns:
            ToolSpec with name, description, parameters schema
        """
        from app.providers.base import ToolSpec

        # Map tool names to their arg models
        arg_models = {
            "search_knowledge": SearchKnowledgeArgs,
            "find_available_slots": FindSlotsArgs,
            "identify_patient": IdentifyPatientArgs,
            "list_my_appointments": ListMyAppointmentsArgs,
            "get_appointment": GetAppointmentArgs,
            "propose_booking": ProposeBookingArgs,
            "propose_reschedule": ProposeRescheduleArgs,
            "propose_cancellation": ProposeCancellationArgs,
            "propose_profile_update": ProposeProfileUpdateArgs,
            "recall_memory": RecallMemoryArgs,
            "propose_forget": ProposeForgetArgs,
            "decline": DeclineArgs,
        }

        model = arg_models.get(name)
        if not model:
            raise ValueError(f"Unknown tool: {name}")

        return ToolSpec(
            name=name,
            description=f"Tool: {name}",
            parameters=model.model_json_schema(),
        )

    # Placeholder implementations (to be filled by actual tool logic)
    async def _search_knowledge(self, args: dict, turn, deps) -> dict:
        """Search knowledge base."""
        # Placeholder
        return {"sources": []}

    async def _find_available_slots(self, args: dict, turn, deps) -> dict:
        """Find available appointment slots."""
        # Placeholder
        return {"slots": []}

    async def _identify_patient(self, args: dict, turn, deps) -> dict:
        """Identify patient by phone and surname."""
        # Placeholder
        from app.protocol.errors import DomainError
        raise DomainError("PATIENT_NOT_FOUND", "Patient not found")

    async def _list_my_appointments(self, args: dict, turn, deps) -> dict:
        """List patient's appointments."""
        return {"appointments": []}

    async def _get_appointment(self, args: dict, turn, deps) -> dict:
        """Get appointment by reference."""
        from app.protocol.errors import DomainError
        raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

    async def _propose_booking(self, args: dict, turn, deps) -> dict:
        """Propose a booking action."""
        # Placeholder
        return {"action_id": "act_123", "kind": "book"}

    async def _propose_reschedule(self, args: dict, turn, deps) -> dict:
        """Propose a reschedule action."""
        return {"action_id": "act_124", "kind": "reschedule"}

    async def _propose_cancellation(self, args: dict, turn, deps) -> dict:
        """Propose a cancellation action."""
        return {"action_id": "act_125", "kind": "cancel"}

    async def _propose_profile_update(self, args: dict, turn, deps) -> dict:
        """Propose a profile update action."""
        return {"action_id": "act_126", "kind": "profile_update"}

    async def _recall_memory(self, args: dict, turn, deps) -> dict:
        """Recall memories."""
        return {"items": []}

    async def _propose_forget(self, args: dict, turn, deps) -> dict:
        """Propose forgetting a memory."""
        return {"action_id": "act_127", "kind": "forget"}

    async def _decline(self, args: dict, turn, deps) -> dict:
        """Decline to answer (medical advice or out of scope)."""
        return {"reason": args.get("reason", "medical_advice")}

