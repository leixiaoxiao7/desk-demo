"""Tool definitions, dispatch, and terminal decision logic.

Implements tool parameter models, TOOL_REGISTRY, dispatch_tools with all 9 rules,
and decide_terminal per TECH_PLAN §7.7.
"""
from __future__ import annotations

import logging
from typing import Literal

logger = logging.getLogger(__name__)

from pydantic import BaseModel, Field

from app.agent.templates import build_patient_label, build_target_label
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


class ListDoctorsArgs(BaseModel):
    """Args for list_doctors tool."""

    model_config = {"extra": "forbid"}

    branch: str | None = Field(default=None, max_length=40)
    service_id: ServiceId | None = None
    language: Lang | None = None
    keyword: str | None = Field(default=None, max_length=40)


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
    "list_doctors": ListDoctorsArgs,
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


# Lazily loaded Clinic domain object (schedule math needs the typed model,
# not the raw clinic.json dict)
_clinic_obj = None


def _get_clinic():
    """Load and cache the Clinic domain object."""
    global _clinic_obj
    if _clinic_obj is None:
        from app.domain.clinic import load_clinic

        _clinic_obj = load_clinic()
    return _clinic_obj


def _fold(text: str | None) -> str:
    """Casefold + strip spaces for fuzzy matching."""
    return (text or "").casefold().replace(" ", "")


def _pick(localized, lang: Lang) -> str:
    """Pick one language from a LocalizedName-like object."""
    return getattr(localized, lang, None) or getattr(localized, "yue", "") or getattr(localized, "en", "")


_WEEKDAY_NAMES = {
    "yue": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"],
    "zh": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"],
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
}
_SESSION_NAMES = {
    "yue": {"am": "上午", "pm": "下午"},
    "zh": {"am": "上午", "pm": "下午"},
    "en": {"am": "morning", "pm": "afternoon"},
}
_WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _format_schedule(schedule: dict, lang: Lang) -> str:
    """Humanize a doctor's weekly schedule, e.g. '星期一上午/下午; 星期三上午'."""
    days = _WEEKDAY_NAMES.get(lang, _WEEKDAY_NAMES["en"])
    sessions = _SESSION_NAMES.get(lang, _SESSION_NAMES["en"])
    parts = []
    for i, day in enumerate(_WEEKDAY_KEYS):
        slots = schedule.get(day) or []
        if not slots:
            continue
        sess = "/".join(sessions[s] for s in ("am", "pm") if s in slots)
        parts.append(f"{days[i]} {sess}" if lang == "en" else f"{days[i]}{sess}")
    return "; ".join(parts)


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


def resolve_booking_party(
    patient,
    *,
    for_whom: str,
    relation: Relation | None,
    patient_name: str | None,
    phone: str | None,
) -> tuple[str, str, Relation | None]:
    """Fill patient_name and phone per booking SOP for self/family bookings.

    Returns (patient_name, phone, relation_for_payload).

    The caller is the contact person: when the LLM omits phone (the booking
    SOP tells it not to pass phone for self/family, and a voice caller cannot
    recite a third party's number), fill it from the caller's profile.
    """
    from app.protocol.errors import DomainError, ErrorCode

    if for_whom == "other":
        if not patient_name:
            raise DomainError(
                ErrorCode.TOOL_ARGS_INVALID,
                "patient_name is required when for_whom is other",
            )
        if not phone and patient is not None:
            phone = patient.phone
        if not phone:
            raise DomainError(
                ErrorCode.TOOL_ARGS_INVALID,
                "phone is required when for_whom is other; ask the caller for a contact number",
            )
        # Keep a stated relation (Literal-validated upstream) so the confirm
        # path can record the proxy relative in family_members.
        return patient_name, phone, relation

    if patient is None:
        raise DomainError(
            ErrorCode.IDENTITY_REQUIRED,
            "Must be identified to book for self or family",
        )

    if not phone:
        phone = patient.phone

    if for_whom == "self":
        if not patient_name:
            patient_name = patient.name_zh or patient.name_en or patient.preferred_call
        if not patient_name or not phone:
            raise DomainError(
                ErrorCode.TOOL_ARGS_INVALID,
                "Could not resolve patient name for self booking",
            )
        return patient_name, phone, None

    if for_whom == "family":
        if not relation and patient_name:
            # Explicit name without relation: book as a generic family contact
            # rather than failing a voice flow the caller cannot repair.
            relation = "other"
        if not relation:
            raise DomainError(
                ErrorCode.TOOL_ARGS_INVALID,
                "relation is required when for_whom is family (mother/father/son/daughter/spouse/sibling/other)",
            )
        if not patient_name:
            matches = [m for m in patient.family if m.relation == relation]
            if len(matches) == 1:
                member = matches[0]
                patient_name = member.name_zh or member.name_en
            elif len(matches) > 1:
                raise DomainError(
                    ErrorCode.FAMILY_MEMBER_AMBIGUOUS,
                    f"Multiple family members with relation {relation}",
                )
            else:
                raise DomainError(
                    ErrorCode.FAMILY_MEMBER_NOT_FOUND,
                    f"No family member with relation {relation} in confirmed profile",
                )
        if not patient_name or not phone:
            raise DomainError(
                ErrorCode.TOOL_ARGS_INVALID,
                "Could not resolve family member for booking",
            )
        return patient_name, phone, relation

    raise DomainError(ErrorCode.TOOL_ARGS_INVALID, f"Invalid for_whom: {for_whom}")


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
            "list_doctors": self._list_doctors,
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
            "list_doctors": ListDoctorsArgs,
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

    # Readback template vars helpers.
    # propose_* results feed decide_terminal -> Terminal.vars; every placeholder
    # referenced by the readback templates must be present or rendering crashes.
    @staticmethod
    def _reply_lang(turn) -> Lang:
        return getattr(turn, "reply_lang", None) or "yue"

    @staticmethod
    def _split_slot_start(slot_start: str | None) -> tuple[str, str]:
        """Split 'YYYY-MM-DDTHH:MM' into (date, time) for readback vars.

        The time part is normalized to HH:MM: runtime slots are tz-aware
        isoformat ("2026-12-14T09:00:00+08:00"), and the readback must not
        show or speak the seconds and offset.
        """
        if not slot_start or "T" not in slot_start:
            return slot_start or "", ""
        date_part, time_part = slot_start.split("T", 1)
        return date_part, time_part[:5]

    @staticmethod
    def _new_view(kind: str, title: str, lines: list) -> "ActionView":
        """Build an ActionView shell; server fields are backfilled after propose()."""
        from app.protocol.views import ActionView

        return ActionView(
            action_id="",
            version=1,
            kind=kind,
            status="pending",
            payload_hash="",
            expires_at="",
            title=title,
            lines=lines,
        )

    @staticmethod
    def _fill_view(pending) -> None:
        """Copy server-assigned fields onto the stored view before emitting."""
        view = pending.view
        view.action_id = pending.action_id
        view.version = pending.version
        view.kind = pending.kind
        view.status = pending.status
        view.payload_hash = pending.payload_hash
        view.expires_at = pending.expires_at.isoformat()

    def _clinic_doctor(self, deps, query: str | None) -> tuple[str, str]:
        """Best-effort (doctor display name, branch display name) from clinic_data."""
        clinic = getattr(deps, "clinic_data", None) or {}
        lang: Lang = "yue"
        if query:
            folded = query.casefold().replace(" ", "")
            for doc in clinic.get("doctors", []):
                names = [doc.get("name", {}).get(lang, "")]
                names.extend(doc.get("aliases", []))
                if any(folded and folded in str(n).casefold().replace(" ", "") for n in names):
                    branch_id = doc.get("branch", "")
                    branch_name = next(
                        (
                            b.get("name", {}).get(lang, branch_id)
                            for b in clinic.get("branches", [])
                            if b.get("id") == branch_id
                        ),
                        branch_id,
                    )
                    return doc.get("name", {}).get(lang, query), branch_name
        return query or "", ""

    def _clinic_service_name(self, deps, service_id: str | None, lang: Lang) -> str:
        clinic = getattr(deps, "clinic_data", None) or {}
        for svc in clinic.get("services", []):
            if svc.get("id") == service_id:
                return svc.get("name", {}).get(lang, service_id or "")
        return service_id or ""

    # ====================
    # TOOL IMPLEMENTATIONS
    # ====================

    async def _search_knowledge(self, args: dict, turn, deps) -> dict:
        """Search knowledge base."""
        query = args.get("query", "")
        knowledge_index = getattr(deps, "knowledge_index", None)

        if not knowledge_index:
            return {"tool": "search_knowledge", "sources": []}

        results = await knowledge_index.search(query)

        # Register source labels so the citation gate accepts [S#] in the reply
        speech = getattr(turn, "speech", None)
        if speech:
            for r in results:
                speech.add_citation(r.label)

        sources = []
        for r in results:
            sources.append({
                "label": r.label,
                "doc_id": r.doc_id,
                "title": r.title,
                "snippet": r.text[:200],
                "score": r.score,
            })

        return {"tool": "search_knowledge", "sources": sources}

    async def _list_doctors(self, args: dict, turn, deps) -> dict:
        """List doctors with full localized profiles, filtered by branch,
        service, language, or a free-text keyword (matched against specialty,
        bio, names and aliases). Grounds doctor recommendations in clinic.json
        instead of truncated KB snippets."""
        clinic = _get_clinic()
        lang = self._reply_lang(turn)

        service_id = args.get("service_id")
        language = args.get("language")
        keyword = _fold(args.get("keyword"))
        branch_id = None

        branch_q = _fold(args.get("branch"))
        if branch_q:
            for b in clinic.branches:
                candidates = [b.id, b.name.yue, b.name.en, b.name.zh, *b.aliases]
                if any(branch_q in _fold(c) for c in candidates if c):
                    branch_id = b.id
                    break
            if branch_id is None:
                return {"tool": "list_doctors", "doctors": [], "count": 0,
                        "error": "branch_not_found"}

        matches = []
        for doc in clinic.doctors:
            if branch_id and doc.branch != branch_id:
                continue
            if service_id and service_id not in doc.services:
                continue
            if language and language not in doc.languages:
                continue
            if keyword:
                haystacks = [
                    doc.specialty,
                    doc.name.yue, doc.name.en, doc.name.zh,
                    *doc.aliases,
                    doc.profile.get("yue", ""),
                    doc.profile.get("en", ""),
                    doc.profile.get("zh", ""),
                ]
                if not any(keyword in _fold(h) for h in haystacks if h):
                    continue
            matches.append(doc)

        doctors_out = []
        for doc in matches:
            branch = clinic.get_branch(doc.branch)
            profile_text = (
                doc.profile.get(lang)
                or doc.profile.get("yue")
                or doc.profile.get("en")
                or ""
            )
            doctors_out.append({
                "id": doc.id,
                "name": _pick(doc.name, lang),
                "name_en": doc.name.en,
                "branch_id": doc.branch,
                "branch": _pick(branch.name, lang) if branch else doc.branch,
                "specialty": doc.specialty,
                "languages": doc.languages,
                "services": [
                    _pick(svc.name, lang) if (svc := clinic.get_service(sid)) else sid
                    for sid in doc.services
                ],
                "schedule": _format_schedule(doc.schedule, lang),
                "profile": profile_text,
            })

        return {"tool": "list_doctors", "doctors": doctors_out, "count": len(doctors_out)}

    async def _find_available_slots(self, args: dict, turn, deps) -> dict:
        """Find available appointment slots."""
        from datetime import datetime, time as dt_time
        from app.domain.schedule import find_available, normalize_start

        # Get dependencies
        clinic_data = getattr(deps, "clinic_data", None)
        repo = getattr(deps, "repo", None)

        if not clinic_data or not repo:
            return {"tool": "find_available_slots", "slots": []}

        # Parse args
        doctor_name = args.get("doctor")
        branches = args.get("branches")
        date_str = args.get("date")
        at_time_str = args.get("at_time")
        part_of_day = args.get("part_of_day", "any")
        service_id = args.get("service_id")
        doctor_language = args.get("doctor_language")
        earliest = args.get("earliest", False)

        # Map doctor name to doctor_id via the domain resolver.
        # The resolver handles titles (陳醫生/Dr Chan), aliases, fuzzy ASR
        # typos, and — critically — ambiguous names: "陳醫生" must ask the
        # caller which Dr Chan, not silently pick the first substring match.
        doctor_id = None
        if doctor_name:
            from app.domain import resolve_doctor
            from app.protocol.errors import DomainError, ErrorCode

            try:
                doctor_id = resolve_doctor(_get_clinic(), doctor_name)
            except DomainError as e:
                if e.code == ErrorCode.DOCTOR_AMBIGUOUS:
                    return {
                        "tool": "find_available_slots",
                        "slots": [],
                        "error": "doctor_ambiguous",
                        "candidates": e.candidates,
                    }
                return {
                    "tool": "find_available_slots",
                    "slots": [],
                    "error": "doctor_not_found",
                    "query": doctor_name,
                }

        # Map branch names to branch_ids
        branch_ids = None
        if branches:
            branch_ids = []
            for branch_name in branches:
                branch_name_folded = branch_name.casefold().replace(" ", "")
                for branch in clinic_data.get("branches", []):
                    branch_names = [branch.get("name", {}).get("yue", ""), branch.get("name", {}).get("en", ""), branch.get("name", {}).get("zh", "")]
                    branch_names.extend(branch.get("aliases", []))
                    if any(branch_name_folded in str(n).casefold().replace(" ", "") for n in branch_names if n):
                        branch_ids.append(branch.get("id"))
                        break

        # Reject silently-degraded queries: an at_time without a date, or a
        # date/time string we cannot parse, must surface as an explicit error
        # observation instead of widening the search to "any date/any time".
        if at_time_str and not date_str:
            return {
                "tool": "find_available_slots",
                "slots": [],
                "error": "at_time_requires_date",
            }

        # Parse date
        from datetime import date as dt_date
        date_obj = None
        if date_str:
            try:
                date_obj = dt_date.fromisoformat(date_str)
            except ValueError:
                return {
                    "tool": "find_available_slots",
                    "slots": [],
                    "error": "invalid_date",
                    "query": date_str,
                }

        # Parse time
        at_time_obj = None
        if at_time_str:
            try:
                at_time_obj = datetime.strptime(at_time_str, "%H:%M").time()
            except ValueError:
                return {
                    "tool": "find_available_slots",
                    "slots": [],
                    "error": "invalid_time",
                    "query": at_time_str,
                }

        # Build is_slot_booked adapter. Both sides are normalized to the
        # canonical naive "YYYY-MM-DDTHH:MM" form: runtime slots are tz-aware
        # isoformat ("2026-12-08T09:00:00+08:00") while seed/legacy rows store
        # "2026-12-08T09:00"; exact-string matching never saw seed bookings
        # and offered taken slots as free (double-booking).
        booked_slots = await repo.get_booked_slots()
        booked_set = {
            (doctor_id, normalize_start(start)) for doctor_id, start in booked_slots
        }

        class SlotChecker:
            def is_slot_booked(self, doctor_id: str, start_dt: datetime) -> bool:
                return (doctor_id, start_dt.strftime("%Y-%m-%dT%H:%M")) in booked_set

        # Find available slots
        from app.clock import now
        now_dt = now()

        slots = find_available(
            clinic=_get_clinic(),
            repo=SlotChecker(),
            now=now_dt,
            doctor_ids=[doctor_id] if doctor_id else None,
            branch_ids=branch_ids,
            d=date_obj,
            at_time=at_time_obj,
            part_of_day=part_of_day,
            service_id=service_id,
            doctor_language=doctor_language,
            earliest=earliest,
        )

        # Update session.offered_slots
        session = turn.session
        if not hasattr(session, "offered_slots"):
            session.offered_slots = set()

        # Limit to 6 slots returned, and update offered_slots (cap at 30)
        result_slots = []
        for slot in slots[:6]:
            # Get doctor and branch names
            doctor = next((d for d in clinic_data.get("doctors", []) if d.get("id") == slot.doctor_id), None)
            branch = next((b for b in clinic_data.get("branches", []) if b.get("id") == slot.branch_id), None)
            service = next((s for s in clinic_data.get("services", []) if s.get("id") == slot.service_id), None)

            lang = getattr(turn, "reply_lang", "yue")
            doctor_name = doctor.get("name", {}).get(lang, slot.doctor_id) if doctor else slot.doctor_id
            branch_name = branch.get("name", {}).get(lang, slot.branch_id) if branch else slot.branch_id
            service_name = service.get("name", {}).get(lang, slot.service_id) if service else slot.service_id

            result_slots.append({
                "doctor_id": slot.doctor_id,
                "doctor_name": doctor_name,
                "branch_id": slot.branch_id,
                "branch_name": branch_name,
                "service_id": slot.service_id,
                "service_name": service_name,
                "start": slot.start.isoformat(),
            })

            # Add to offered_slots (canonical form, matching SlotChecker and
            # the propose/execute validators)
            session.offered_slots.add((slot.doctor_id, slot.start.strftime("%Y-%m-%dT%H:%M")))

            # Cap offered_slots at 30 (drop oldest arbitrarily)
            if len(session.offered_slots) > 30:
                session.offered_slots = set(list(session.offered_slots)[-30:])

        return {"tool": "find_available_slots", "slots": result_slots}

    async def _identify_patient(self, args: dict, turn, deps) -> dict:
        """Identify patient by phone and surname."""
        from app.protocol.errors import DomainError
        from app.voice.normalize import to_digits

        # Normalize phone
        phone_raw = args.get("phone", "")
        phone = to_digits(phone_raw)

        # Check format: 8 digits starting with 2-9
        import re
        if not re.fullmatch(r"[2-9]\d{7}", phone):
            raise DomainError("PATIENT_NOT_FOUND", "Invalid phone format")

        surname = args.get("surname", "")

        # Query repo
        repo = getattr(deps, "repo", None)
        if not repo:
            raise DomainError("PATIENT_NOT_FOUND", "Repository not available")

        patients = await repo.query_patients_by_phone(phone)

        # Filter by surname (contained in name_zh)
        matches = []
        for p in patients:
            name_zh = p.get("name_zh", "")
            if surname in name_zh:
                matches.append(p)

        if not matches:
            raise DomainError("PATIENT_NOT_FOUND", "Patient not found")

        # Take first match
        patient = matches[0]

        # Set session.patient_id
        turn.session.patient_id = patient["patient_id"]

        try:
            from app.protocol.views import profile_view_from_context

            ctx = await deps.profile_store.get_context(patient["patient_id"])
            if ctx:
                turn.session.patient = ctx
                await deps.session_repo.update_session_patient(
                    turn.session.session_id, patient["patient_id"]
                )
                await turn.emit(
                    "patient_identified", {"profile": profile_view_from_context(ctx)}
                )
        except Exception:
            logger.warning("Failed to publish identified patient", exc_info=True)

        # Return result
        return {
            "tool": "identify_patient",
            "patient_id": patient["patient_id"],
            "preferred_call": patient.get("preferred_call", ""),
            "name": patient.get("name_zh", ""),
        }

    async def _list_my_appointments(self, args: dict, turn, deps) -> dict:
        """List patient's appointments."""
        from app.protocol.errors import DomainError

        # Require identity
        if not turn.session.patient_id:
            raise DomainError("IDENTITY_REQUIRED", "Must be identified to list appointments")

        repo = getattr(deps, "repo", None)
        if not repo:
            return {"tool": "list_my_appointments", "appointments": []}

        # Query appointments
        appointments = repo.query_appointments(
            patient_id=turn.session.patient_id,
            status="booked",
            order_by="start",
        )

        # Get clinic_data for name resolution
        clinic_data = getattr(deps, "clinic_data", {})
        lang = getattr(turn, "reply_lang", "yue")

        result_appointments = []
        for apt in appointments:
            # Resolve names
            doctor = next((d for d in clinic_data.get("doctors", []) if d.get("id") == apt.get("doctor_id")), None)
            branch = next((b for b in clinic_data.get("branches", []) if b.get("id") == apt.get("branch_id")), None)
            service = next((s for s in clinic_data.get("services", []) if s.get("id") == apt.get("service_id")), None)

            doctor_name = doctor.get("name", {}).get(lang, apt.get("doctor_id", "")) if doctor else apt.get("doctor_id", "")
            branch_name = branch.get("name", {}).get(lang, apt.get("branch_id", "")) if branch else apt.get("branch_id", "")
            service_name = service.get("name", {}).get(lang, apt.get("service_id", "")) if service else apt.get("service_id", "")

            result_appointments.append({
                "ref": apt.get("ref", ""),
                "patient_name": apt.get("patient_name", ""),
                "doctor_id": apt.get("doctor_id", ""),
                "doctor_name": doctor_name,
                "branch_name": branch_name,
                "service_name": service_name,
                "start": apt.get("start", ""),
            })

        return {"tool": "list_my_appointments", "appointments": result_appointments}

    async def _get_appointment(self, args: dict, turn, deps) -> dict:
        """Get appointment by reference."""
        from app.protocol.errors import DomainError

        ref = args.get("ref", "")
        phone = args.get("phone", "")

        repo = getattr(deps, "repo", None)
        if not repo:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Repository not available")

        # Query by ref
        appointment = await repo.execute(
            "SELECT * FROM appointments WHERE ref = ? AND status = 'booked'",
            (ref,),
            fetch_one=True
        )

        if not appointment:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

        # Verify phone matches
        from app.voice.normalize import to_digits
        phone_digits = to_digits(phone)
        apt_phone = appointment.get("phone", "")

        if phone_digits != apt_phone:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

        # Resolve names
        clinic_data = getattr(deps, "clinic_data", {})
        lang = getattr(turn, "reply_lang", "yue")

        doctor = next((d for d in clinic_data.get("doctors", []) if d.get("id") == appointment.get("doctor_id")), None)
        branch = next((b for b in clinic_data.get("branches", []) if b.get("id") == appointment.get("branch_id")), None)
        service = next((s for s in clinic_data.get("services", []) if s.get("id") == appointment.get("service_id")), None)

        doctor_name = doctor.get("name", {}).get(lang, appointment.get("doctor_id", "")) if doctor else appointment.get("doctor_id", "")
        branch_name = branch.get("name", {}).get(lang, appointment.get("branch_id", "")) if branch else appointment.get("branch_id", "")
        service_name = service.get("name", {}).get(lang, appointment.get("service_id", "")) if service else appointment.get("service_id", "")

        return {
            "tool": "get_appointment",
            "ref": appointment.get("ref", ""),
            "patient_name": appointment.get("patient_name", ""),
            "doctor_id": appointment.get("doctor_id", ""),
            "doctor_name": doctor_name,
            "branch_id": appointment.get("branch_id", ""),
            "branch_name": branch_name,
            "service_id": appointment.get("service_id", ""),
            "service_name": service_name,
            "start": appointment.get("start", ""),
        }

    async def _propose_booking(self, args: dict, turn, deps) -> dict:
        """Propose a booking action."""
        from app.domain.schedule import normalize_start
        from app.protocol.views import ActionView, ActionLine

        # Get action_service
        action_service = getattr(deps, "action_service", None)
        if not action_service:
            from app.protocol.errors import DomainError
            raise DomainError("TOOL_FAILED", "Action service not available")

        # Parse args
        doctor_name = args.get("doctor", "")
        slot_start = args.get("slot_start", "")
        service_id = args.get("service_id")
        for_whom = args.get("for_whom", "self")
        relation = args.get("relation")
        patient_name = args.get("patient_name")
        phone = args.get("phone")

        # Canonical slot form ("YYYY-MM-DDTHH:MM") so the pending payload,
        # the SLOT_TAKEN re-check, and the stored appointment all agree.
        try:
            slot_start = normalize_start(slot_start)
        except ValueError:
            from app.protocol.errors import DomainError
            raise DomainError(
                "TOOL_ARGS_INVALID",
                f"Invalid slot_start: {args.get('slot_start')!r}; expected ISO datetime like 2026-12-10T09:30",
            )

        patient_ctx = None
        patient_id = turn.session.patient_id if hasattr(turn.session, "patient_id") else None
        if patient_id:
            profile_store = getattr(deps, "profile_store", None)
            if profile_store:
                patient_ctx = await profile_store.get_context(patient_id)

        patient_name, phone, relation = resolve_booking_party(
            patient_ctx,
            for_whom=for_whom,
            relation=relation,
            patient_name=patient_name,
            phone=phone,
        )

        # Map doctor name to doctor_id (accept a bare doctor id too)
        clinic_data = getattr(deps, "clinic_data", {})
        doctor_id = None
        doctor_name_folded = doctor_name.casefold().replace(" ", "")
        for doc in clinic_data.get("doctors", []):
            if doctor_name_folded == str(doc.get("id", "")).casefold():
                doctor_id = doc.get("id")
                break
        if not doctor_id:
            for doc in clinic_data.get("doctors", []):
                doc_names = [doc.get("name", {}).get("yue", ""), doc.get("name", {}).get("en", ""), doc.get("name", {}).get("zh", "")]
                doc_names.extend(doc.get("aliases", []))
                if any(doctor_name_folded in str(n).casefold().replace(" ", "") for n in doc_names if n):
                    doctor_id = doc.get("id")
                    break

        if not doctor_id:
            from app.protocol.errors import DomainError
            raise DomainError("TOOL_ARGS_INVALID", f"Unknown doctor: {doctor_name}")

        # Get doctor, branch, service details
        doctor = next((d for d in clinic_data.get("doctors", []) if d.get("id") == doctor_id), None)
        if not doctor:
            from app.protocol.errors import DomainError
            raise DomainError("TOOL_ARGS_INVALID", f"Doctor not found: {doctor_id}")

        branch_id = doctor.get("branch", "")
        branch = next((b for b in clinic_data.get("branches", []) if b.get("id") == branch_id), None)
        service = next((s for s in clinic_data.get("services", []) if s.get("id") == service_id), None)

        lang = self._reply_lang(turn)
        doctor_display = doctor.get("name", {}).get(lang, doctor_id)
        branch_display = branch.get("name", {}).get(lang, branch_id) if branch else branch_id
        service_display = service.get("name", {}).get(lang, service_id) if service else service_id

        # Build payload
        payload = {
            "doctor_id": doctor_id,
            "branch_id": branch_id,
            "service_id": service_id,
            "start": slot_start,
            "patient_name": patient_name,
            "phone": phone,
            "for_whom": for_whom,
            "patient_id": patient_id,
            "relation": relation if for_whom in ("family", "other") else "self",
        }

        # Build ActionView
        lines = []
        lines.append(ActionLine(label="医生" if lang == "zh" else ("醫生" if lang == "yue" else "Doctor"), value=doctor_display))
        lines.append(ActionLine(label="分店" if lang == "zh" else ("分店" if lang == "yue" else "Branch"), value=branch_display))

        # Parse date/time
        date_str, time_str = self._split_slot_start(slot_start)
        lines.append(ActionLine(label="日期时间" if lang == "zh" else ("日期時間" if lang == "yue" else "Date & Time"), value=f"{date_str} {time_str}"))

        # Service object
        patient_label = build_patient_label(patient_name, relation, lang, True) if patient_name else (patient_name or "")
        lines.append(ActionLine(label="服务对象" if lang == "zh" else ("服務對象" if lang == "yue" else "For"), value=patient_label))

        # Phone last 4
        phone_last4 = phone[-4:] if phone and len(phone) >= 4 else (phone or "")
        lines.append(ActionLine(label="电话尾号" if lang == "zh" else ("電話尾號" if lang == "yue" else "Phone ending"), value=phone_last4))

        title = "確認預約" if lang == "yue" else ("确认预约" if lang == "zh" else "Confirm booking")
        view = self._new_view("book", title, lines)

        # Propose via action_service
        pending = await action_service.propose(turn.session, "book", payload, view)
        self._fill_view(pending)

        # Emit action_proposed event
        await turn.emit("action_proposed", {"action": pending.view.model_dump()})

        # Build vars for readback template
        vars_dict = {
            "patient_label": patient_label,
            "doctor_name": doctor_display,
            "branch_name": branch_display,
            "date": date_str,
            "time": time_str,
            "service_name": service_display,
            "phone_last4": phone_last4,
        }

        return {
            "tool": "propose_booking",
            "action_id": pending.action_id,
            "kind": "book",
            "vars": vars_dict,
        }

    async def _propose_reschedule(self, args: dict, turn, deps) -> dict:
        """Propose a reschedule action."""
        from app.protocol.errors import DomainError
        from app.protocol.views import ActionView, ActionLine
        from datetime import datetime
        from app.voice.normalize import to_digits

        # Check if reschedule is enabled
        settings = getattr(deps, "settings", None)
        if settings and not settings.enable_reschedule:
            raise DomainError("TOOL_FAILED", "Reschedule is disabled (P1)")

        # Get args
        ref = args.get("ref", "")
        new_slot_start = args.get("new_slot_start", "")
        doctor_name = args.get("doctor")
        phone = args.get("phone")

        # Canonical slot form (see _propose_booking).
        from app.domain.schedule import normalize_start
        try:
            new_slot_start = normalize_start(new_slot_start)
        except ValueError:
            raise DomainError(
                "TOOL_ARGS_INVALID",
                f"Invalid new_slot_start: {args.get('new_slot_start')!r}; expected ISO datetime like 2026-12-10T09:30",
            )

        # Get appointment
        repo = getattr(deps, "repo", None)
        if not repo:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Repository not available")

        appointment = await repo.execute(
            "SELECT * FROM appointments WHERE ref = ? AND status = 'booked'",
            (ref,),
            fetch_one=True
        )
        if not appointment:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

        # Verify phone if provided
        if phone:
            phone_digits = to_digits(phone)
            if phone_digits != appointment.get("phone", ""):
                raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

        # Determine target doctor
        clinic_data = getattr(deps, "clinic_data", {})
        if doctor_name:
            # Map doctor name to doctor_id (same logic as _propose_booking)
            doctor_id = None
            doctor_name_folded = doctor_name.casefold().replace(" ", "")
            for doc in clinic_data.get("doctors", []):
                if doctor_name_folded == str(doc.get("id", "")).casefold():
                    doctor_id = doc.get("id")
                    break
            if not doctor_id:
                for doc in clinic_data.get("doctors", []):
                    doc_names = [doc.get("name", {}).get("yue", ""), doc.get("name", {}).get("en", ""), doc.get("name", {}).get("zh", "")]
                    doc_names.extend(doc.get("aliases", []))
                    if any(doctor_name_folded in str(n).casefold().replace(" ", "") for n in doc_names if n):
                        doctor_id = doc.get("id")
                        break

            if not doctor_id:
                raise DomainError("TOOL_ARGS_INVALID", f"Unknown doctor: {doctor_name}")
        else:
            # Use existing doctor
            doctor_id = appointment.get("doctor_id")

        # Get doctor, branch, service details for display
        doctor = next((d for d in clinic_data.get("doctors", []) if d.get("id") == doctor_id), None)
        if not doctor:
            raise DomainError("TOOL_ARGS_INVALID", f"Doctor not found: {doctor_id}")

        branch_id = doctor.get("branch", "")
        branch = next((b for b in clinic_data.get("branches", []) if b.get("id") == branch_id), None)

        lang = self._reply_lang(turn)
        doctor_display = doctor.get("name", {}).get(lang, doctor_id)
        branch_display = branch.get("name", {}).get(lang, branch_id) if branch else branch_id

        # Get old and new datetime strings
        old_start = appointment.get("start", "")
        old_date_str, old_time_str = self._split_slot_start(old_start)
        new_date_str, new_time_str = self._split_slot_start(new_slot_start)

        # Build view
        lines = []
        lines.append(ActionLine(label="预约编号" if lang == "zh" else ("預約編號" if lang == "yue" else "Reference"), value=ref))
        lines.append(ActionLine(label="原时间" if lang == "zh" else ("原時間" if lang == "yue" else "Original time"), value=f"{old_date_str} {old_time_str}"))
        lines.append(ActionLine(label="新时间" if lang == "zh" else ("新時間" if lang == "yue" else "New time"), value=f"{new_date_str} {new_time_str}"))
        lines.append(ActionLine(label="医生" if lang == "zh" else ("醫生" if lang == "yue" else "Doctor"), value=doctor_display))
        lines.append(ActionLine(label="分店" if lang == "zh" else ("分店" if lang == "yue" else "Branch"), value=branch_display))

        title = "改期確認" if lang == "yue" else ("改期确认" if lang == "zh" else "Reschedule")
        view = self._new_view("reschedule", title, lines)

        # Build payload
        payload = {
            "ref": ref,
            "doctor_id": doctor_id,
            "branch_id": branch_id,
            "service_id": appointment.get("service_id"),
            "start": new_slot_start,
            "old_start": old_start,
            "patient_name": appointment.get("patient_name"),
            "phone": appointment.get("phone"),
            "patient_id": appointment.get("patient_id"),
            "relation": appointment.get("relation"),
        }

        # Propose via action_service
        action_service = getattr(deps, "action_service", None)
        if not action_service:
            raise DomainError("TOOL_FAILED", "Action service not available")

        pending = await action_service.propose(turn.session, "reschedule", payload, view)
        self._fill_view(pending)

        # Emit action_proposed event
        await turn.emit("action_proposed", {"action": pending.view.model_dump()})

        # Build vars for readback template
        vars_dict = {
            "ref": ref,
            "old_date": old_date_str,
            "old_time": old_time_str,
            "date": new_date_str,
            "time": new_time_str,
            "doctor_name": doctor_display,
            "branch_name": branch_display,
        }

        return {
            "tool": "propose_reschedule",
            "action_id": pending.action_id,
            "kind": "reschedule",
            "vars": vars_dict,
        }

    async def _propose_cancellation(self, args: dict, turn, deps) -> dict:
        """Propose a cancellation action."""
        from app.protocol.errors import DomainError
        from app.protocol.views import ActionView, ActionLine
        from datetime import datetime, timedelta

        ref = args.get("ref", "")
        phone = args.get("phone")

        # Get appointment
        repo = getattr(deps, "repo", None)
        if not repo:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Repository not available")

        appointment = await repo.execute(
            "SELECT * FROM appointments WHERE ref = ? AND status = 'booked'",
            (ref,),
            fetch_one=True
        )
        if not appointment:
            raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

        # Verify phone if provided
        if phone:
            from app.voice.normalize import to_digits
            phone_digits = to_digits(phone)
            if phone_digits != appointment.get("phone", ""):
                raise DomainError("APPOINTMENT_NOT_FOUND", "Appointment not found")

        # Check cutoff time
        clinic_data = getattr(deps, "clinic_data", {})
        cancel_cutoff_minutes = clinic_data.get("group", {}).get("cancel_cutoff_minutes", 120)

        from app.clock import now, TIMEZONE
        now_dt = now()
        start_str = appointment.get("start", "")
        start_dt = datetime.fromisoformat(start_str).replace(tzinfo=TIMEZONE)

        time_until_start = start_dt - now_dt
        if time_until_start < timedelta(minutes=cancel_cutoff_minutes):
            raise DomainError("CANCEL_TOO_LATE", f"Cannot cancel within {cancel_cutoff_minutes} minutes of appointment")

        # Build view
        lang = self._reply_lang(turn)
        doctor = next((d for d in clinic_data.get("doctors", []) if d.get("id") == appointment.get("doctor_id")), None)
        doctor_display = doctor.get("name", {}).get(lang, appointment.get("doctor_id", "")) if doctor else appointment.get("doctor_id", "")

        date_str, time_str = self._split_slot_start(start_str)

        lines = []
        lines.append(ActionLine(label="预约编号" if lang == "zh" else ("預約編號" if lang == "yue" else "Reference"), value=ref))
        lines.append(ActionLine(label="医生" if lang == "zh" else ("醫生" if lang == "yue" else "Doctor"), value=doctor_display))
        lines.append(ActionLine(label="日期时间" if lang == "zh" else ("日期時間" if lang == "yue" else "Date & Time"), value=f"{date_str} {time_str}"))

        title = "確認取消" if lang == "yue" else ("确认取消" if lang == "zh" else "Confirm cancellation")
        view = self._new_view("cancel", title, lines)

        # Build payload
        payload = {
            "ref": ref,
            "appointment_id": appointment.get("appointment_id", ""),
        }

        # Propose via action_service
        action_service = getattr(deps, "action_service", None)
        if not action_service:
            raise DomainError("TOOL_FAILED", "Action service not available")

        pending = await action_service.propose(turn.session, "cancel", payload, view)
        self._fill_view(pending)

        # Emit action_proposed event
        await turn.emit("action_proposed", {"action": pending.view.model_dump()})

        # Build vars
        vars_dict = {
            "ref": ref,
            "date": date_str,
            "time": time_str,
            "doctor_name": doctor_display,
        }

        return {
            "tool": "propose_cancellation",
            "action_id": pending.action_id,
            "kind": "cancel",
            "vars": vars_dict,
        }

    async def _propose_profile_update(self, args: dict, turn, deps) -> dict:
        """Propose a profile update action."""
        from app.protocol.views import ActionView, ActionLine
        from app.domain.names import resolve_name

        # Parse args
        target = args.get("target", "self")
        relation = args.get("relation") if target == "family" else None
        name_heard = args.get("name_heard", "")
        spelling_explanation = args.get("spelling_explanation")
        reading_explanation = args.get("reading_explanation")
        name_en = args.get("name_en")
        preferred_call = args.get("preferred_call")
        phone = args.get("phone")
        consent_memory = args.get("consent_memory")

        # Resolve name
        resolution = resolve_name(
            name_heard=name_heard,
            spelling_explanation=spelling_explanation,
            reading_explanation=reading_explanation,
            name_en=name_en,
        )

        # Build payload
        payload = {
            "target": target,
            "relation": relation,
            "name": resolution.name,
            "name_en": resolution.name_en,
            "spelling_note": resolution.spelling_note,
            "reading_aliases": resolution.reading_aliases,
            "preferred_call": preferred_call,
            "phone": phone,
            "consent_memory": consent_memory,
            "changed_from_heard": resolution.changed_from_heard,
        }

        # Build view
        lang = self._reply_lang(turn)
        target_label = build_target_label(relation, lang)

        lines = []
        lines.append(ActionLine(label="对象" if lang == "zh" else ("對象" if lang == "yue" else "Target"), value=target_label))

        name_display = resolution.name or resolution.name_en or name_heard
        lines.append(ActionLine(label="名字" if lang == "zh" else ("名字" if lang == "yue" else "Name"), value=name_display))

        if resolution.spelling_note:
            lines.append(ActionLine(label="写法" if lang == "zh" else ("寫法" if lang == "yue" else "Spelling"), value=resolution.spelling_note))

        if resolution.reading_aliases:
            reading_note = "，".join(f"{k}讀{v}" if lang in ["yue", "zh"] else f"{k}→{v}" for k, v in resolution.reading_aliases.items())
            lines.append(ActionLine(label="读音" if lang == "zh" else ("讀音" if lang == "yue" else "Reading"), value=reading_note))

        if phone:
            phone_last4 = phone[-4:] if len(phone) >= 4 else phone
            lines.append(ActionLine(label="电话尾号" if lang == "zh" else ("電話尾號" if lang == "yue" else "Phone ending"), value=phone_last4))

        title = "確認資料" if lang == "yue" else ("确认资料" if lang == "zh" else "Confirm profile")
        view = self._new_view("profile_update", title, lines)

        # Propose via action_service
        action_service = getattr(deps, "action_service", None)
        if not action_service:
            from app.protocol.errors import DomainError
            raise DomainError("TOOL_FAILED", "Action service not available")

        pending = await action_service.propose(turn.session, "profile_update", payload, view)
        self._fill_view(pending)

        # Emit action_proposed event
        await turn.emit("action_proposed", {"action": pending.view.model_dump()})

        # Build vars for readback
        reading_note_display = ""
        if resolution.reading_aliases:
            if lang == "yue":
                reading_note_display = "，".join(f"{k}讀{v}" for k, v in resolution.reading_aliases.items()) + "。"
            elif lang == "zh":
                reading_note_display = "，".join(f"{k}读{v}" for k, v in resolution.reading_aliases.items()) + "。"
            else:
                reading_note_display = "Pronounced " + ", ".join(f"{k} like {v}" for k, v in resolution.reading_aliases.items()) + ". "

        vars_dict = {
            "target_label": target_label,
            "name": name_display,
            "spelling_note": resolution.spelling_note or "",
            "reading_note": reading_note_display,
        }

        return {
            "tool": "propose_profile_update",
            "action_id": pending.action_id,
            "kind": "profile_update",
            "spelling_note": resolution.spelling_note,  # For decide_terminal to pick readback_profile vs readback_profile_plain
            "vars": vars_dict,
        }

    async def _recall_memory(self, args: dict, turn, deps) -> dict:
        """Recall memories."""
        from app.protocol.errors import DomainError

        # Require identity
        if not turn.session.patient_id:
            raise DomainError("IDENTITY_REQUIRED", "Must be identified to recall memory")

        query = args.get("query", "") or turn.user_text

        # Get soft_memory
        soft_memory = getattr(deps, "soft_memory", None)
        if not soft_memory:
            return {"tool": "recall_memory", "items": []}

        # Search
        items = await soft_memory.search(turn.session.patient_id, query, limit=5)

        # Format results
        result_items = []
        for i, item in enumerate(items, start=1):
            result_items.append({
                "label": f"M{i}",
                "text": item.text,
                "created_at": item.created_at if item.created_at else "",
            })

        # Register labels so the citation gate accepts [M#] in the reply
        speech = getattr(turn, "speech", None)
        if speech:
            for item in result_items:
                speech.add_citation(item["label"])

        return {"tool": "recall_memory", "items": result_items}

    async def _propose_forget(self, args: dict, turn, deps) -> dict:
        """Propose forgetting a memory."""
        from app.protocol.errors import DomainError
        from app.protocol.views import ActionView, ActionLine

        # Require identity
        if not turn.session.patient_id:
            raise DomainError("IDENTITY_REQUIRED", "Must be identified to forget")

        label = args.get("label", "")

        # Resolve item from turn.issued_labels (label → (kind, item_id))
        issued_labels = getattr(turn, "issued_labels", {})
        if label not in issued_labels:
            raise DomainError("TOOL_ARGS_INVALID", f"Unknown label: {label}")

        kind, item_id = issued_labels[label]

        # Normalize item reference for _execute_forget: profile facts already
        # carry a "profile:"/"family:" prefix; soft memories need "soft:".
        if kind in ("soft", "memory"):
            item_ref = item_id if str(item_id).startswith("soft:") else f"soft:{item_id}"
        else:
            item_ref = str(item_id)

        # Get item display text
        item_text = ""
        if kind == "profile":
            # Fetch from profile_store
            profile_store = getattr(deps, "profile_store", None)
            if profile_store:
                context = await profile_store.get_context(turn.session.patient_id)
                facts = context.facts()
                for fact_id, fact_text in facts:
                    if fact_id == item_id:
                        item_text = fact_text
                        break
        elif kind in ("soft", "memory"):
            # Fetch from soft_memory (protocol has list/delete, no get)
            soft_memory = getattr(deps, "soft_memory", None)
            if soft_memory:
                memory_item = None
                if hasattr(soft_memory, "get"):
                    memory_item = await soft_memory.get(turn.session.patient_id, item_id)
                else:
                    for m in await soft_memory.list(turn.session.patient_id):
                        if m.id == item_id:
                            memory_item = m
                            break
                if memory_item:
                    item_text = memory_item.text

        if not item_text:
            item_text = label

        # Build payload
        payload = {
            "item_id": item_ref,
            "kind": kind,
        }

        # Build view
        lang = self._reply_lang(turn)
        lines = []
        lines.append(ActionLine(label="项目" if lang == "zh" else ("項目" if lang == "yue" else "Item"), value=item_text))

        title = "確認刪除" if lang == "yue" else ("确认删除" if lang == "zh" else "Confirm deletion")
        view = self._new_view("forget", title, lines)

        # Propose via action_service
        action_service = getattr(deps, "action_service", None)
        if not action_service:
            raise DomainError("TOOL_FAILED", "Action service not available")

        pending = await action_service.propose(turn.session, "forget", payload, view)
        self._fill_view(pending)

        # Emit action_proposed event
        await turn.emit("action_proposed", {"action": pending.view.model_dump()})

        # Build vars
        vars_dict = {
            "item": item_text,
        }

        return {
            "tool": "propose_forget",
            "action_id": pending.action_id,
            "kind": "forget",
            "vars": vars_dict,
        }

    async def _decline(self, args: dict, turn, deps) -> dict:
        """Decline to answer (medical advice or out of scope)."""
        return {"tool": "decline", "reason": args.get("reason", "medical_advice")}

