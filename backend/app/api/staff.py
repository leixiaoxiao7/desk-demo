"""Staff API endpoints for session management and patient modifications."""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import clock
from app.deps import get_deps
from app.domain.names import kinship_relation
from app.protocol.views import profile_view_from_context
from app.runtime.latency import latency_stats

logger = logging.getLogger(__name__)

router = APIRouter()


# Request/Response models
class UpdateSessionStatusRequest(BaseModel):
    """Request to update session status."""

    status: str  # active/ended/handoff
    staff_note: str | None = None


class UpdateSessionMetadataRequest(BaseModel):
    """Request to update session metadata."""

    staff_note: str | None = None
    tags: list[str] | None = None


class UpdatePatientRequest(BaseModel):
    """Request to update patient profile."""

    name_zh: str | None = None
    name_en: str | None = None
    spelling_note: str | None = None
    preferred_call: str | None = None
    lang_pref: str | None = None
    consent_memory: bool | None = None
    needs_name_review: bool | None = None


class UpdateAppointmentRequest(BaseModel):
    """Request to update appointment."""

    status: str | None = None  # booked/cancelled
    start: str | None = None  # ISO8601


# ====================
# Session endpoints
# ====================


@router.get("/api/staff/sessions")
async def list_sessions(status: str | None = None, limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """List sessions with optional status filter.

    Args:
        status: Filter by status (active/ended/handoff) or None for all
        limit: Maximum number of sessions to return (default 50)
        offset: Offset for pagination (default 0)

    Returns:
        {sessions: [{session_id, patient_id, patient_name, status, started_at, last_turn_at,
                     ended_at, message_count, has_handoff, tags}], total}
    """
    deps = get_deps()

    try:
        sessions = await deps.session_repo.list_sessions(status, limit, offset)

        # Count total
        if status:
            total_rows = await deps.repo.execute(
                "SELECT COUNT(*) as count FROM sessions WHERE status = ?", (status,), fetch_one=True
            )
        else:
            total_rows = await deps.repo.execute(
                "SELECT COUNT(*) as count FROM sessions", fetch_one=True
            )
        total = total_rows["count"] if total_rows else 0

        # Format response
        result = []
        for s in sessions:
            patient_name = s.get("preferred_call") or s.get("name_zh") or s.get("name_en") or "Unknown"
            result.append({
                "session_id": s["session_id"],
                "patient_id": s["patient_id"],
                "patient_name": patient_name,
                "status": s["status"],
                "started_at": s["started_at"],
                "last_turn_at": s["last_turn_at"],
                "ended_at": s["ended_at"],
                "message_count": s["message_count"],
                "has_handoff": s["has_handoff"],
                "tags": s["tags"],
            })

        return {"sessions": result, "total": total}

    except Exception as e:
        logger.error(f"Failed to list sessions: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to list sessions")


@router.get("/api/staff/live-sessions")
async def list_live_sessions() -> dict[str, Any]:
    """In-memory active and resumable sessions for staff monitoring."""
    from app.api.ws import get_registry

    deps = get_deps()
    registry = get_registry()
    entries: list[dict[str, Any]] = []

    for session, _registry_detached in registry.live():
        state = session.state
        ctx = state.patient
        if not ctx and state.patient_id:
            try:
                ctx = await deps.profile_store.get_context(state.patient_id)
            except Exception:
                logger.warning(
                    "Failed to load patient %s for live session",
                    state.patient_id,
                    exc_info=True,
                )

        phone_last4: str | None = None
        patient_name: str | None = None
        preferred_call: str | None = None
        if ctx:
            patient_name = ctx.name_zh or ctx.name_en
            preferred_call = ctx.preferred_call
            if ctx.phone and len(ctx.phone) >= 4:
                phone_last4 = ctx.phone[-4:]

        participants = session.outbox.participant_count()
        entries.append({
            "session_id": state.session_id,
            "ref": state.ref,
            "status": "active" if participants > 0 else "detached",
            "patient_id": state.patient_id,
            "patient_name": patient_name,
            "preferred_call": preferred_call,
            "phone_last4": phone_last4,
            "lang_mode": state.lang_mode,
            "human_takeover": state.human_takeover,
            "voice_mode": state.voice_mode,
            "busy": session.active_turn_no() is not None,
            "has_pending": session.pending_view() is not None,
            "participants": participants,
            "monitors": session.outbox.monitor_count(),
            "started_at_ms": session.started_at_ms,
            "last_activity_ms": session.outbox.last_activity_ms,
        })

    entries.sort(key=lambda row: row["started_at_ms"], reverse=True)
    return {"sessions": entries}


@router.get("/api/staff/sessions/{session_id}")
async def get_session_detail(session_id: str) -> dict[str, Any]:
    """Get detailed session information.

    Args:
        session_id: Session identifier

    Returns:
        {session: {session_id, patient_id, status, lang_mode, started_at, ended_at, staff_note, tags},
         patient: ProfileView | null,
         messages: [{message_id, turn_no, seq, role, text, lang, created_at}],
         events: [{event_type, turn_no, payload_json, created_at}],
         traces: [{turn_id, data}],
         handoffs: [{id, reason, status, created_at}]}
    """
    deps = get_deps()

    try:
        detail = await deps.session_repo.get_session_detail(session_id)
        if not detail:
            raise HTTPException(status_code=404, detail="Session not found")

        # Build patient profile view if present
        patient_view = None
        if detail["session"]["patient_id"]:
            try:
                patient = await deps.profile_store.get_context(detail["session"]["patient_id"])
                if patient:
                    patient_view = profile_view_from_context(patient)
            except Exception as e:
                logger.warning(f"Failed to load patient context: {e}")

        return {
            "session": detail["session"],
            "patient": patient_view,
            "messages": detail["messages"],
            "events": detail["events"],
            "traces": detail["traces"],
            "handoffs": detail["handoffs"],
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get session detail: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to get session detail")


@router.patch("/api/staff/sessions/{session_id}/status")
async def update_session_status(session_id: str, request: UpdateSessionStatusRequest) -> dict[str, Any]:
    """Update session status and optional note.

    Args:
        session_id: Session identifier
        request: Status update request

    Returns:
        {ok: true}
    """
    deps = get_deps()

    try:
        # Update session status
        ended_at = clock.now().isoformat() if request.status in ("ended", "handoff") else None
        await deps.session_repo.update_session_status(session_id, request.status, ended_at)

        # Update note if provided
        if request.staff_note is not None:
            await deps.session_repo.update_session_staff(session_id, request.staff_note, None)

        # Write action_log
        await deps.repo.execute(
            """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"staff_{session_id[:8]}",
                1,
                "staff_update_session",
                session_id,
                "staff",
                json.dumps({"status": request.status, "staff_note": request.staff_note}, ensure_ascii=False),
                clock.now().isoformat(),
            ),
        )

        return {"ok": True}

    except Exception as e:
        logger.error(f"Failed to update session status: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update session status")


@router.patch("/api/staff/sessions/{session_id}/metadata")
async def update_session_metadata(
    session_id: str, request: UpdateSessionMetadataRequest
) -> dict[str, Any]:
    """Update session metadata (note and tags).

    Args:
        session_id: Session identifier
        request: Metadata update request

    Returns:
        {ok: true}
    """
    deps = get_deps()

    try:
        await deps.session_repo.update_session_staff(session_id, request.staff_note, request.tags)

        # Write action_log
        await deps.repo.execute(
            """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"staff_{session_id[:8]}",
                1,
                "staff_update_session",
                session_id,
                "staff",
                json.dumps({"staff_note": request.staff_note, "tags": request.tags}, ensure_ascii=False),
                clock.now().isoformat(),
            ),
        )

        return {"ok": True}

    except Exception as e:
        logger.error(f"Failed to update session metadata: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update session metadata")


# ====================
# Patient endpoints
# ====================


@router.patch("/api/staff/patients/{patient_id}")
async def update_patient(patient_id: str, request: UpdatePatientRequest) -> dict[str, Any]:
    """Update patient profile (staff modification).

    Args:
        patient_id: Patient identifier
        request: Patient update request

    Returns:
        {ok: true, profile: ProfileView}
    """
    deps = get_deps()

    try:
        # Build update dict
        updates = {}
        if request.name_zh is not None:
            updates["name_zh"] = request.name_zh
        if request.name_en is not None:
            updates["name_en"] = request.name_en
        if request.spelling_note is not None:
            updates["spelling_note"] = request.spelling_note
        if request.preferred_call is not None:
            updates["preferred_call"] = request.preferred_call
        if request.lang_pref is not None:
            updates["lang_pref"] = request.lang_pref
        if request.consent_memory is not None:
            updates["consent_memory"] = 1 if request.consent_memory else 0
        if request.needs_name_review is not None:
            updates["needs_name_review"] = 1 if request.needs_name_review else 0

        if not updates:
            raise HTTPException(status_code=400, detail="No fields to update")

        # Build SQL update
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        set_clause += ", updated_at = ?"
        values = list(updates.values()) + [clock.now().isoformat(), patient_id]

        await deps.repo.execute(
            f"UPDATE patients SET {set_clause} WHERE patient_id = ?",
            tuple(values),
        )

        # Write action_log
        await deps.repo.execute(
            """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"staff_{patient_id}",
                1,
                "staff_update_patient",
                "staff",  # Special marker for staff actions
                "staff",
                json.dumps({"patient_id": patient_id, **updates}, ensure_ascii=False),
                clock.now().isoformat(),
            ),
        )

        # Push to active sessions with this patient
        await _push_patient_update_to_sessions(patient_id, deps)

        # Load updated profile
        patient = await deps.profile_store.get_context(patient_id)
        profile_view = profile_view_from_context(patient)

        return {"ok": True, "profile": profile_view}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update patient: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update patient")


async def _push_patient_update_to_sessions(patient_id: str, deps) -> None:
    """Push patient update to all active sessions with this patient.

    Args:
        patient_id: Patient identifier
        deps: Dependencies
    """
    try:
        # Get registry from ws.py
        from app.api.ws import get_registry

        registry = get_registry()
        if not registry:
            logger.warning("Registry not available, cannot push patient updates")
            return

        # Reload patient context
        patient = await deps.profile_store.get_context(patient_id)
        if not patient:
            return

        profile_view = profile_view_from_context(patient)

        # Iterate through active sessions
        for session_id in list(registry._sessions.keys()):
            session = registry.get(session_id)
            if session and session.state.patient_id == patient_id:
                # Update session's patient context
                session.state.patient = patient

                # Push patient_identified event
                try:
                    await session._emit("patient_identified", {"profile": profile_view})
                    logger.info(f"Pushed patient update to session {session_id}")
                except Exception as e:
                    logger.error(f"Failed to push to session {session_id}: {e}")

    except Exception as e:
        logger.error(f"Failed to push patient updates: {e}", exc_info=True)


# ====================
# Patient registration (profile + optional household link)
# ====================

_FAMILY_RELATIONS = frozenset({"mother", "father", "son", "daughter", "spouse", "sibling", "other"})

_COMPOUND_SURNAMES = ("歐陽", "欧阳", "司徒", "上官", "諸葛", "诸葛", "司馬", "司马")


class CreatePatientRequest(BaseModel):
    """Register a new patient profile, optionally linked to a known account."""

    name_zh: str | None = None
    name_en: str | None = None
    preferred_call: str | None = None
    phone: str | None = None  # optional for dependents sharing the account's number
    lang_pref: str | None = None
    account_patient_id: str | None = None  # link as a family member of this account
    relation: str | None = None  # enum value; defaults to the member row's / "other"
    relation_label: str | None = None  # 外公/外婆 … display label for relation='other'
    member_id: str | None = None  # promote this existing family row to a full profile


def _surname_zh(name_zh: str | None) -> str | None:
    if not name_zh:
        return None
    for cs in _COMPOUND_SURNAMES:
        if name_zh.startswith(cs):
            return cs
    return name_zh[0]


async def _next_id(repo, table: str, column: str, prefix: str, start: int) -> str:
    """Next zero-padded id (P0005 / F0004) — same scheme as ActionService."""
    row = await repo.execute(f"SELECT {column} FROM {table} ORDER BY {column} DESC LIMIT 1", fetch_one=True)
    num = int(row[column][1:]) + 1 if row else start
    return f"{prefix}{num:04d}"


async def _create_patient_with_link(deps, req: CreatePatientRequest) -> dict[str, Any]:
    """Create a patients row; when account_patient_id is given, also create or
    reuse the account's family_members row and link the new profile to it.

    member_id promotes an existing family row (e.g. a voice-saved 家属) to a
    full profile. Phone is optional for dependents who share the account's
    number — a non-numeric placeholder keeps the UNIQUE constraint satisfied
    and can never collide with real phone searches.
    """
    repo = deps.repo
    now_iso = clock.now().isoformat()

    member = None
    if req.member_id:
        if not req.account_patient_id:
            raise HTTPException(status_code=400, detail="member_id requires account_patient_id")
        member = await repo.execute(
            "SELECT * FROM family_members WHERE member_id = ? AND patient_id = ?",
            (req.member_id, req.account_patient_id),
            fetch_one=True,
        )
        if not member:
            raise HTTPException(status_code=404, detail="Family member not found on this account")

    name_zh = req.name_zh or (member.get("name_zh") if member else None)
    name_en = req.name_en or (member.get("name_en") if member else None)
    if not name_zh and not name_en:
        raise HTTPException(status_code=400, detail="name_zh or name_en is required")

    relation = None
    if req.account_patient_id:
        account = await repo.execute(
            "SELECT patient_id FROM patients WHERE patient_id = ?", (req.account_patient_id,), fetch_one=True
        )
        if not account:
            raise HTTPException(status_code=404, detail="Account patient not found")
        relation = req.relation or (member.get("relation") if member else None) or "other"
        if relation not in _FAMILY_RELATIONS:
            raise HTTPException(status_code=400, detail=f"Invalid relation: {relation}")
    elif req.relation or req.relation_label:
        raise HTTPException(status_code=400, detail="relation requires account_patient_id")

    if req.phone:
        dup = await repo.execute("SELECT patient_id FROM patients WHERE phone = ?", (req.phone,), fetch_one=True)
        if dup:
            raise HTTPException(status_code=409, detail=f"Phone already registered to {dup['patient_id']}")

    patient_id = await _next_id(repo, "patients", "patient_id", "P", 3)
    phone = req.phone or f"M-{patient_id}"  # placeholder: reached via the account's number

    member_id = None
    relation_label = req.relation_label
    if req.account_patient_id:
        if member:
            member_id = member["member_id"]
            # A promoted kinship placeholder (外公) keeps the term as its label.
            previous_name = member.get("name_zh") or member.get("name_en")
            if relation_label is None and kinship_relation(previous_name):
                relation_label = previous_name.strip()
            await repo.execute(
                """UPDATE family_members
                   SET relation = ?, relation_label = COALESCE(?, relation_label),
                       name_zh = ?, name_en = ?, updated_at = ?
                   WHERE member_id = ?""",
                (relation, relation_label, name_zh, name_en, now_iso, member_id),
            )
        else:
            existing = await repo.execute(
                "SELECT member_id FROM family_members WHERE patient_id = ? AND (name_zh = ? OR name_en = ?)",
                (req.account_patient_id, name_zh or "", name_en or ""),
                fetch_one=True,
            )
            if existing:
                member_id = existing["member_id"]
                await repo.execute(
                    "UPDATE family_members"
                    " SET relation = ?, relation_label = COALESCE(?, relation_label), updated_at = ?"
                    " WHERE member_id = ?",
                    (relation, relation_label, now_iso, member_id),
                )
            else:
                member_id = await _next_id(repo, "family_members", "member_id", "F", 2)
                await repo.execute(
                    """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                                   spelling_note, reading_aliases, needs_name_review,
                                                   proxy_confirmed_at, created_at, updated_at, relation_label)
                       VALUES (?, ?, ?, ?, ?, NULL, '{}', 0, ?, ?, ?, ?)""",
                    (
                        member_id, req.account_patient_id, relation, name_zh, name_en,
                        now_iso, now_iso, now_iso, relation_label,
                    ),
                )

    await repo.insert_patient(
        patient_id=patient_id,
        phone=phone,
        name_zh=name_zh,
        name_en=name_en,
        surname_zh=_surname_zh(name_zh),
        surname_en=name_en.split()[0] if name_en else None,
        preferred_call=req.preferred_call,
        spelling_note=None,
        reading_aliases={"linked_member_id": member_id} if member_id else {},
        lang_pref=req.lang_pref,
        consent_memory=False,
        created_at=now_iso,
    )

    await repo.execute(
        """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            f"staff_create_{patient_id}",
            1,
            "staff_create_patient",
            "staff",
            "staff",
            json.dumps(
                {
                    "patient_id": patient_id,
                    "name_zh": name_zh,
                    "account_patient_id": req.account_patient_id,
                    "relation": relation,
                    "relation_label": relation_label,
                    "member_id": member_id,
                },
                ensure_ascii=False,
            ),
            now_iso,
        ),
    )

    return {"ok": True, "patient_id": patient_id, "member_id": member_id}


@router.post("/api/staff/patients")
async def create_patient(request: CreatePatientRequest) -> dict[str, Any]:
    """Register a new patient profile, optionally linked as family of a known account.

    Returns {ok, patient_id, member_id?, detail} where detail is the same
    payload as GET /api/staff/patients/{patient_id}.
    """
    deps = get_deps()
    try:
        result = await _create_patient_with_link(deps, request)
        detail = await _patient_staff_detail(deps, result["patient_id"])
        return {**result, "detail": detail}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to create patient: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to create patient")


# ====================
# Appointment endpoints
# ====================


@router.patch("/api/staff/appointments/{ref}")
async def update_appointment(ref: str, request: UpdateAppointmentRequest) -> dict[str, Any]:
    """Update appointment (staff modification).

    Args:
        ref: Appointment reference
        request: Appointment update request

    Returns:
        {ok: true}
    """
    deps = get_deps()

    try:
        # Build update dict
        updates = {}
        if request.status is not None:
            updates["status"] = request.status
        if request.start is not None:
            updates["start"] = request.start

        if not updates:
            raise HTTPException(status_code=400, detail="No fields to update")

        # Build SQL update
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        set_clause += ", updated_at = ?"
        values = list(updates.values()) + [clock.now().isoformat(), ref]

        result = await deps.repo.execute(
            f"UPDATE appointments SET {set_clause} WHERE ref = ?",
            tuple(values),
        )

        # Write action_log (unique action_id per write — PK is (action_id, version),
        # reusing staff_{ref} would 500 every repeat PATCH on the same appointment)
        await deps.repo.execute(
            """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"staff_{ref}_{clock.now().strftime('%Y%m%d%H%M%S%f')}",
                1,
                "staff_update_appointment",
                "staff",
                "staff",
                json.dumps({"ref": ref, **updates}, ensure_ascii=False),
                clock.now().isoformat(),
            ),
        )

        return {"ok": True}

    except Exception as e:
        logger.error(f"Failed to update appointment: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update appointment")


# ====================
# Overview endpoint (existing)
# ====================


@router.get("/api/staff/overview")
async def get_staff_overview() -> dict[str, Any]:
    """Get staff overview with handoffs and today's bookings.

    Returns:
        {handoffs: [...], appointments_today: [...], sessions_today: [...]}
    """
    deps = get_deps()

    try:
        # Get handoffs
        handoffs = await deps.repo.execute(
            """SELECT id, session_id, reason, transcript_excerpt, created_at, status
               FROM handoffs
               ORDER BY created_at DESC
               LIMIT 50""",
            fetch_all=True,
        )

        # Get today's assistant bookings
        from datetime import datetime, timezone

        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0).isoformat()
        appointments = await deps.repo.execute(
            """SELECT a.ref, a.patient_name, a.phone, a.doctor_id, a.start, a.service_id, a.branch_id
               FROM appointments a
               WHERE a.created_by = 'assistant' AND a.start >= ? AND a.status = 'booked'
               ORDER BY a.start
               LIMIT 100""",
            (today_start,),
            fetch_all=True,
        )

        # Format appointments (hide full phone, only last 4)
        for apt in appointments:
            phone = apt["phone"]
            apt["phone_last4"] = phone[-4:] if len(phone) >= 4 else phone
            del apt["phone"]

            # Get doctor name from clinic data
            doctor = next((d for d in deps.clinic_data.get("doctors", []) if d["id"] == apt["doctor_id"]), None)
            apt["doctor_name"] = doctor.get("name", {}).get("yue", "Unknown") if doctor else "Unknown"

            # Get service name
            service = next((s for s in deps.clinic_data.get("services", []) if s["id"] == apt["service_id"]), None)
            apt["service_name"] = service.get("name", {}).get("yue", "Unknown") if service else "Unknown"

        # Get today's sessions (new addition)
        sessions = await deps.repo.execute(
            """SELECT s.session_id, s.patient_id, s.status, s.started_at,
                      p.preferred_call, p.name_zh, p.name_en,
                      (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.session_id) as message_count
               FROM sessions s
               LEFT JOIN patients p ON s.patient_id = p.patient_id
               WHERE s.started_at >= ?
               ORDER BY s.started_at DESC
               LIMIT 20""",
            (today_start,),
            fetch_all=True,
        )

        # Format sessions
        sessions_result = []
        for s in sessions:
            patient_name = s["preferred_call"] or s["name_zh"] or s["name_en"] or "Unknown"
            sessions_result.append({
                "session_id": s["session_id"],
                "patient_name": patient_name,
                "status": s["status"],
                "started_at": s["started_at"],
                "message_count": s["message_count"],
            })

        return {
            "handoffs": handoffs,
            "appointments_today": appointments,
            "sessions_today": sessions_result,
        }

    except Exception as e:
        logger.error(f"Failed to get staff overview: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to get staff overview")


# ====================
# Doctor directory & schedule
# ====================


@router.get("/api/staff/doctors")
async def list_doctors() -> dict[str, Any]:
    """List all doctors with branch/service names and weekly schedule.

    Returns:
        {doctors: [{id, name, name_yue, name_en, branch_id, branch_name, specialty,
                    languages, service_ids, service_names, schedule}]}
    """
    deps = get_deps()

    try:
        branches = {b["id"]: b for b in deps.clinic_data.get("branches", [])}
        services = {s["id"]: s for s in deps.clinic_data.get("services", [])}

        doctors = []
        for d in deps.clinic_data.get("doctors", []):
            branch = branches.get(d["branch"], {})
            doctors.append({
                "id": d["id"],
                "name": d.get("name", {}).get("zh", d["id"]),
                "name_yue": d.get("name", {}).get("yue", ""),
                "name_en": d.get("name", {}).get("en", ""),
                "branch_id": d["branch"],
                "branch_name": branch.get("name", {}).get("zh", d["branch"]),
                "specialty": d.get("specialty", ""),
                "languages": d.get("languages", []),
                "profile": d.get("profile", {}),
                "service_ids": d.get("services", []),
                "service_names": [
                    services.get(sid, {}).get("name", {}).get("zh", sid)
                    for sid in d.get("services", [])
                ],
                "schedule": d.get("schedule", {}),
            })

        return {"doctors": doctors}

    except Exception as e:
        logger.error(f"Failed to list doctors: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to list doctors")


@router.get("/api/staff/doctors/{doctor_id}/week")
async def get_doctor_week_schedule(doctor_id: str, start: str | None = None) -> dict[str, Any]:
    """Get a doctor's 7-day schedule with booked/available slots.

    Args:
        doctor_id: Doctor identifier
        start: Week start date (YYYY-MM-DD), defaults to today (HK time)

    Returns:
        {doctor_id, week_start, days: [{date, weekday, closed, parts,
            slots: [{start, time, booked, patient_name}]}]}
    """
    from datetime import date as date_cls, datetime, timedelta

    from app.domain.clinic import load_clinic
    from app.domain.schedule import doctor_slots

    deps = get_deps()

    try:
        clinic = load_clinic()
        doctor = clinic.get_doctor(doctor_id)
        if not doctor:
            raise HTTPException(status_code=404, detail="Doctor not found")

        # Week range
        if start:
            try:
                week_start = date_cls.fromisoformat(start)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid start date, expected YYYY-MM-DD")
        else:
            week_start = clock.today()
        week_end = week_start + timedelta(days=6)

        # Booked slots this week. DB stores start either naive local ("2026-12-07T09:00",
        # seed) or tz-aware isoformat (runtime bookings) — normalize to naive HK local key.
        rows = await deps.repo.execute(
            """SELECT start, patient_name FROM appointments
               WHERE doctor_id = ? AND status = 'booked'
                 AND DATE(start) >= ? AND DATE(start) <= ?""",
            (doctor_id, week_start.isoformat(), week_end.isoformat()),
            fetch_all=True,
        )
        booked_map: dict[str, str] = {}
        for r in rows:
            try:
                dt = datetime.fromisoformat(r["start"])
                if dt.tzinfo is not None:
                    dt = dt.astimezone(clock.TIMEZONE).replace(tzinfo=None)
                booked_map[dt.strftime("%Y-%m-%dT%H:%M")] = r["patient_name"]
            except (ValueError, TypeError):
                continue

        weekdays = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        days = []
        for i in range(7):
            d = week_start + timedelta(days=i)
            weekday = weekdays[d.weekday()]
            slots = []
            for slot_dt in doctor_slots(clinic, doctor_id, d):
                key = slot_dt.strftime("%Y-%m-%dT%H:%M")
                patient_name = booked_map.get(key)
                slots.append({
                    "start": key,
                    "time": slot_dt.strftime("%H:%M"),
                    "booked": patient_name is not None,
                    "patient_name": patient_name,
                })
            days.append({
                "date": d.isoformat(),
                "weekday": weekday,
                "closed": d.isoformat() in clinic.group.closed_dates,
                "parts": doctor.schedule.get(weekday, []),
                "slots": slots,
            })

        return {"doctor_id": doctor_id, "week_start": week_start.isoformat(), "days": days}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get doctor week schedule: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to get doctor week schedule")


# ====================
# Appointments & Patients
# ====================


@router.get("/api/staff/appointments/today")
async def get_today_appointments(status: str | None = None) -> dict[str, Any]:
    """Get upcoming appointments (next 7 days) with patient and doctor details.

    Args:
        status: Optional filter by status (booked/cancelled)

    Returns:
        {appointments: [{ref, doctor_id, doctor_name, branch_id, service_id, service_name,
                         start, patient_name, phone_last4, patient_id, relation, status,
                         created_by, created_at}]}
    """
    deps = get_deps()

    try:
        now = clock.now().isoformat()

        # Build query - get appointments from now to +7 days
        sql = """SELECT ref, doctor_id, branch_id, service_id, start, patient_name,
                        phone, patient_id, relation, status, created_by, created_at
                 FROM appointments
                 WHERE start >= ? AND start < datetime(?, '+7 days')"""
        params: list[Any] = [now, now]

        if status:
            sql += " AND status = ?"
            params.append(status)

        sql += " ORDER BY start ASC"

        appointments = await deps.repo.execute(sql, tuple(params), fetch_all=True)

        # Enrich with doctor/service names
        for apt in appointments:
            phone = apt["phone"]
            apt["phone_last4"] = phone[-4:] if len(phone) >= 4 else phone
            del apt["phone"]

            # Get doctor name
            doctor = next((d for d in deps.clinic_data.get("doctors", []) if d["id"] == apt["doctor_id"]), None)
            apt["doctor_name"] = doctor.get("name", {}).get("zh", "Unknown") if doctor else "Unknown"

            # Get service name
            service = next((s for s in deps.clinic_data.get("services", []) if s["id"] == apt["service_id"]), None)
            apt["service_name"] = service.get("name", {}).get("zh", "Unknown") if service else "Unknown"

        return {"appointments": appointments}

    except Exception as e:
        logger.error(f"Failed to get today appointments: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to get today appointments")


def _annotate_phone(patient: dict[str, Any]) -> None:
    """Keep the full contact phone (reception staff need to call patients back)
    and also expose a last-4 convenience field."""
    phone = patient.get("phone") or ""
    patient["phone"] = phone
    patient["phone_last4"] = phone[-4:] if len(phone) >= 4 else phone


_RELATION_ZH: dict[str, str] = {
    "self": "本人",
    "mother": "母亲",
    "father": "父亲",
    "son": "儿子",
    "daughter": "女儿",
    "spouse": "配偶",
    "sibling": "兄弟姐妹",
    "other": "其他",
}


def _parse_reading_aliases(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}
    if isinstance(raw, dict):
        return raw
    return {}


async def _household_link(deps, patient_row: dict[str, Any]) -> dict[str, Any] | None:
    """If patient is a dependent (e.g. son on mother's account), return account linkage."""
    aliases = _parse_reading_aliases(patient_row.get("reading_aliases"))
    member_id = aliases.get("linked_member_id")
    if not member_id:
        return None

    fm = await deps.repo.execute(
        "SELECT member_id, patient_id, relation, relation_label, name_zh, name_en FROM family_members WHERE member_id = ?",
        (member_id,),
        fetch_one=True,
    )
    if not fm:
        return None

    acc = await deps.repo.execute(
        "SELECT patient_id, name_zh, preferred_call FROM patients WHERE patient_id = ?",
        (fm["patient_id"],),
        fetch_one=True,
    )
    if not acc:
        return None

    rel = fm["relation"]
    rel_zh = fm.get("relation_label") or _RELATION_ZH.get(rel, rel)
    acc_name = acc.get("preferred_call") or acc.get("name_zh") or acc["patient_id"]
    return {
        "account_patient_id": acc["patient_id"],
        "account_name": acc_name,
        "relation_to_account": rel,
        "relation_label": rel_zh,
        "summary": f"{acc_name} · {rel_zh}",
        "member_id": member_id,
    }


def _visible_family_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop placeholder rows named with a bare kinship term (外公/外婆 …) when a
    real-name row with the implied relation exists — the placeholder and that
    person are the same relative recorded twice."""
    def row_name(r: dict[str, Any]) -> str:
        return r.get("name_zh") or r.get("name_en") or ""

    real = [r for r in rows if kinship_relation(row_name(r)) is None]
    visible = []
    for r in rows:
        implied = kinship_relation(row_name(r))
        if implied is not None and any(x.get("relation") == implied for x in real):
            continue
        visible.append(r)
    return visible


def _contacts_summary(contacts: list[dict[str, Any]]) -> str:
    """One-line account contacts for list cards, e.g.
    '家属：李子轩（儿子） · 肖小（其他）；代约：王阿姨'."""
    fam = [
        f"{c['name']}（{c['relation_label']}）" if c.get("relation_label") else c["name"]
        for c in contacts
        if c["source"] == "family"
    ]
    proxy = [c["name"] for c in contacts if c["source"] == "appointment"]
    parts = []
    if fam:
        parts.append("家属：" + " · ".join(fam))
    if proxy:
        parts.append("代约：" + " · ".join(proxy))
    return "；".join(parts)


async def _proxy_contacts_full(deps, patient_row: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """People booked through this account who have no patient file of their own.

    Union of confirmed family_members (source "family") and proxy names seen on
    the account's booked appointments (source "appointment"); family rows win
    on name collisions and the account holder's own name is excluded.
    Kinship-placeholder family rows (name is a bare 外公/外婆 …) and bare
    kinship proxy names fold into the family member of the implied relation.

    Returns (contacts, visible_family_count).
    """
    pid = patient_row["patient_id"]
    contacts: list[dict[str, Any]] = []
    seen: set[str] = set()

    fam_rows = await deps.repo.execute(
        "SELECT member_id, relation, relation_label, name_zh, name_en FROM family_members"
        " WHERE patient_id = ? ORDER BY created_at",
        (pid,),
        fetch_all=True,
    )
    visible_fam = _visible_family_rows(fam_rows)
    visible_relations = {m.get("relation") or "other" for m in visible_fam}
    for m in visible_fam:
        name = m.get("name_zh") or m.get("name_en") or m["member_id"]
        seen.add(name)
        rel = m.get("relation") or "other"
        contacts.append(
            {"name": name, "relation_label": m.get("relation_label") or _RELATION_ZH.get(rel, rel), "source": "family"}
        )

    own_names = {n for n in (patient_row.get("name_zh"), patient_row.get("name_en")) if n}
    apt_rows = await deps.repo.execute(
        "SELECT DISTINCT patient_name, relation FROM appointments"
        " WHERE patient_id = ? AND status = 'booked'",
        (pid,),
        fetch_all=True,
    )
    for a in apt_rows:
        name = a.get("patient_name")
        if not name or name in seen or name in own_names:
            continue
        # A bare kinship proxy (外婆) folds into the family member of that
        # relation instead of duplicating them as a 代约 contact.
        implied = kinship_relation(name)
        if implied is not None and implied in visible_relations:
            continue
        seen.add(name)
        rel = a.get("relation")
        contacts.append(
            {
                "name": name,
                "relation_label": _RELATION_ZH.get(rel, rel) if rel else None,
                "source": "appointment",
            }
        )
    return contacts, len(visible_fam)


async def _proxy_contacts(deps, patient_row: dict[str, Any]) -> list[dict[str, Any]]:
    """Contacts list part of _proxy_contacts_full (kept for focused callers)."""
    contacts, _ = await _proxy_contacts_full(deps, patient_row)
    return contacts


async def _patient_preferences(deps, patient_id: str) -> list[str]:
    """Business-facing visit preferences / notes (plain text, no AI labels)."""
    prefs: list[str] = []
    try:
        memories = await deps.soft_memory.list(patient_id)
        prefs = [hit.text for hit in memories if hit.text]
    except Exception as e:
        logger.warning(f"Preferences for {patient_id}: {e}")
    return prefs


async def _patient_staff_detail(deps, patient_id: str) -> dict[str, Any]:
    """Load patient profile, family, appointments, and relationship graph for staff UI."""
    rows = await deps.repo.execute(
        "SELECT * FROM patients WHERE patient_id = ?", (patient_id,), fetch_all=True
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Patient not found")

    patient_row = dict(rows[0])
    household = await _household_link(deps, patient_row)

    patient = dict(patient_row)
    _annotate_phone(patient)
    # Hide internal linkage key from API consumers; household block carries the relationship.
    aliases = _parse_reading_aliases(patient.get("reading_aliases"))
    if "linked_member_id" in aliases:
        public_aliases = {k: v for k, v in aliases.items() if k != "linked_member_id"}
        patient["reading_aliases"] = public_aliases

    preferences = await _patient_preferences(deps, patient_id)

    family = _visible_family_rows(
        await deps.repo.execute(
            "SELECT * FROM family_members WHERE patient_id = ? ORDER BY created_at",
            (patient_id,),
            fetch_all=True,
        )
    )

    appointments = await deps.repo.execute(
        """SELECT ref, doctor_id, branch_id, service_id, start,
                  patient_name, relation, status, created_by, created_at
           FROM appointments
           WHERE patient_id = ?
           ORDER BY start DESC
           LIMIT 20""",
        (patient_id,),
        fetch_all=True,
    )

    for apt in appointments:
        doctor = next((d for d in deps.clinic_data.get("doctors", []) if d["id"] == apt["doctor_id"]), None)
        apt["doctor_name"] = doctor.get("name", {}).get("zh", "Unknown") if doctor else "Unknown"
        service = next((s for s in deps.clinic_data.get("services", []) if s["id"] == apt["service_id"]), None)
        apt["service_name"] = service.get("name", {}).get("zh", "Unknown") if service else "Unknown"

    center_name = patient.get("preferred_call") or patient.get("name_zh") or patient.get("name_en") or "本人"
    links: list[dict[str, Any]] = []

    if household:
        links.append({
            "link_id": household["account_patient_id"],
            "kind": "household_account",
            "relation": household["relation_to_account"],
            "name": household["account_name"],
            "patient_id": household["account_patient_id"],
        })

    for fm in family:
        link_entry: dict[str, Any] = {
            "link_id": fm["member_id"],
            "kind": "family_profile",
            "relation": fm["relation"],
            "relation_label": fm.get("relation_label"),
            "name": fm.get("name_zh") or fm.get("name_en") or "未命名",
            "member_id": fm["member_id"],
        }
        # Link the dependent's own profile row when one exists (e.g. P0003 ↔ F0001)
        dep = await deps.repo.execute(
            """SELECT patient_id FROM patients
               WHERE reading_aliases LIKE ?""",
            (f'%\"linked_member_id\": \"{fm["member_id"]}\"%',),
            fetch_one=True,
        )
        if dep:
            link_entry["linked_patient_id"] = dep["patient_id"]
            fm["linked_patient_id"] = dep["patient_id"]
        links.append(link_entry)

    seen_proxy: set[tuple[str, str]] = set()
    for apt in appointments:
        rel = apt.get("relation") or "self"
        if rel == "self":
            continue
        key = (apt.get("patient_name") or "", rel)
        if key in seen_proxy:
            continue
        seen_proxy.add(key)
        # Skip if already covered by family profile with same relation+name
        if any(
            (l["kind"] == "family_profile" and l["relation"] == rel
             and l["name"] == apt.get("patient_name"))
            for l in links
        ):
            continue
        # A bare kinship proxy (外婆) is the same person as the family member
        # of the implied relation — fold it into that node instead of drawing
        # a duplicate 代约 spoke.
        implied = kinship_relation(apt.get("patient_name"))
        if implied is not None and any(
            l["kind"] == "family_profile" and l["relation"] == implied for l in links
        ):
            continue
        links.append({
            "link_id": f"apt_{apt['ref']}",
            "kind": "appointment_proxy",
            "relation": rel,
            "name": apt.get("patient_name") or "未命名",
            "appointment_ref": apt["ref"],
        })

    return {
        "patient": patient,
        "family": family,
        "appointments": appointments,
        "household": household,
        "preferences": preferences,
        "relationships": {
            "center": {
                "patient_id": patient_id,
                "name": center_name,
                "relation": "self",
            },
            "links": links,
        },
    }


@router.get("/api/staff/patients")
async def list_patients(q: str | None = None, limit: int = 100) -> dict[str, Any]:
    """List patients for staff directory (optional name/phone filter).

    Returns:
        {patients: [{patient_id, phone_last4, name_zh, name_en, preferred_call, lang_pref,
                     family_count, appointment_count, created_at, household_summary?,
                     contacts_summary?}]}
        family_count counts visible family rows (kinship placeholders folded);
        contacts_summary is the one-line "家属：…（关系）；代约：…" card tag.
    """
    deps = get_deps()

    try:
        sql = """SELECT patient_id, phone, name_zh, name_en, preferred_call, lang_pref, created_at,
                        reading_aliases,
                        (SELECT COUNT(*) FROM family_members fm WHERE fm.patient_id = patients.patient_id)
                            AS family_count,
                        (SELECT COUNT(*) FROM appointments a WHERE a.patient_id = patients.patient_id
                            AND a.status = 'booked') AS upcoming_count
                 FROM patients"""
        params: list[Any] = []

        if q and q.strip():
            like = f"%{q.strip()}%"
            sql += """ WHERE phone LIKE ? OR name_zh LIKE ? OR name_en LIKE ?
                         OR preferred_call LIKE ? OR patient_id LIKE ?"""
            params.extend([like, like, like, like, like])

        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(min(max(limit, 1), 200))

        rows = await deps.repo.execute(sql, tuple(params), fetch_all=True)
        patients = []
        for row in rows:
            item = dict(row)
            household = await _household_link(deps, item)
            if household:
                item["household_summary"] = household["summary"]
            item.pop("reading_aliases", None)
            _annotate_phone(item)
            contacts, family_visible = await _proxy_contacts_full(deps, item)
            item["family_count"] = family_visible
            summary = _contacts_summary(contacts)
            if summary:
                item["contacts_summary"] = summary
            patients.append(item)

        return {"patients": patients, "total": len(patients)}

    except Exception as e:
        logger.error(f"Failed to list patients: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to list patients")


@router.get("/api/staff/patients/search")
async def search_patient(phone: str) -> dict[str, Any]:
    """Search patient by phone number (exact match).

    Returns same payload as GET /api/staff/patients/{patient_id}.
    """
    deps = get_deps()

    try:
        patients = await deps.repo.execute(
            "SELECT patient_id FROM patients WHERE phone = ?", (phone,), fetch_all=True
        )

        if not patients:
            raise HTTPException(status_code=404, detail="Patient not found")

        return await _patient_staff_detail(deps, patients[0]["patient_id"])

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to search patient: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to search patient")


@router.get("/api/staff/patients/{patient_id}")
async def get_patient(patient_id: str) -> dict[str, Any]:
    """Get full patient record with family and relationship graph."""
    deps = get_deps()
    try:
        return await _patient_staff_detail(deps, patient_id)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get patient: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to get patient")


@router.get("/api/staff/latency-stats")
async def get_latency_stats() -> dict[str, Any]:
    """P50/P95 for the last 50 voice turns, plus barge-in server latency."""
    return latency_stats()


@router.get("/api/staff/doctor/{doctor_id}/appointments")
async def get_doctor_appointments(doctor_id: str, date: str | None = None) -> dict[str, Any]:
    """Get appointments for a specific doctor.

    Args:
        doctor_id: Doctor identifier
        date: Optional date filter (YYYY-MM-DD), defaults to next 7 days

    Returns:
        {appointments: [{ref, start, patient_name, phone_last4, service_name, status, ...}]}
    """
    deps = get_deps()

    try:
        if date:
            # Specific date query
            appointments = await deps.repo.execute(
                """SELECT ref, doctor_id, branch_id, service_id, start, patient_name,
                          phone, patient_id, relation, status, created_by, created_at
                   FROM appointments
                   WHERE doctor_id = ? AND DATE(start) = ?
                   ORDER BY start ASC""",
                (doctor_id, date),
                fetch_all=True,
            )
        else:
            # Next 7 days
            now = clock.now().isoformat()
            appointments = await deps.repo.execute(
                """SELECT ref, doctor_id, branch_id, service_id, start, patient_name,
                          phone, patient_id, relation, status, created_by, created_at
                   FROM appointments
                   WHERE doctor_id = ? AND start >= ? AND start < datetime(?, '+7 days')
                   ORDER BY start ASC""",
                (doctor_id, now, now),
                fetch_all=True,
            )

        # Enrich
        for apt in appointments:
            phone = apt["phone"]
            apt["phone_last4"] = phone[-4:] if len(phone) >= 4 else phone
            del apt["phone"]

            service = next((s for s in deps.clinic_data.get("services", []) if s["id"] == apt["service_id"]), None)
            apt["service_name"] = service.get("name", {}).get("zh", "Unknown") if service else "Unknown"

        return {"appointments": appointments}

    except Exception as e:
        logger.error(f"Failed to get doctor appointments: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to get doctor appointments")
