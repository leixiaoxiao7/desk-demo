"""Staff API endpoints for session management and patient modifications."""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import clock
from app.deps import get_deps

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
                    patient_view = {
                        "preferred_call": patient.preferred_call,
                        "name": patient.name_zh,
                        "name_en": patient.name_en,
                        "family": [
                            {"relation": m.relation, "name": m.name_zh or m.name_en or ""}
                            for m in patient.family
                        ],
                        "consent_memory": patient.consent_memory,
                        "lang_pref": patient.lang_pref,
                    }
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
        profile_view = {
            "preferred_call": patient.preferred_call,
            "name": patient.name_zh,
            "name_en": patient.name_en,
            "family": [
                {"relation": m.relation, "name": m.name_zh or m.name_en or ""}
                for m in patient.family
            ],
            "consent_memory": patient.consent_memory,
            "lang_pref": patient.lang_pref,
        }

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

        profile_view = {
            "preferred_call": patient.preferred_call,
            "name": patient.name_zh,
            "name_en": patient.name_en,
            "family": [
                {"relation": m.relation, "name": m.name_zh or m.name_en or ""}
                for m in patient.family
            ],
            "consent_memory": patient.consent_memory,
            "lang_pref": patient.lang_pref,
        }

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

        # Write action_log
        await deps.repo.execute(
            """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"staff_{ref}",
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
# Appointments & Patients
# ====================


@router.get("/api/staff/appointments/today")
async def get_today_appointments(status: str | None = None) -> dict[str, Any]:
    """Get today's appointments with patient and doctor details.

    Args:
        status: Optional filter by status (booked/cancelled)

    Returns:
        {appointments: [{ref, doctor_id, doctor_name, branch_id, service_id, service_name,
                         start, patient_name, phone_last4, patient_id, relation, status,
                         created_by, created_at}]}
    """
    deps = get_deps()

    try:
        today_start = clock.now().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()

        # Build query
        sql = """SELECT ref, doctor_id, branch_id, service_id, start, patient_name,
                        phone, patient_id, relation, status, created_by, created_at
                 FROM appointments
                 WHERE DATE(start) = DATE(?)"""
        params: list[Any] = [today_start]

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


@router.get("/api/staff/patients/search")
async def search_patient(phone: str) -> dict[str, Any]:
    """Search patient by phone number.

    Args:
        phone: Patient phone number

    Returns:
        {patient: {patient_id, phone, name_zh, name_en, preferred_call, lang_pref, ...},
         family: [{member_id, relation, name_zh, name_en, ...}],
         appointments: [{ref, start, doctor_name, service_name, status, ...}]}
    """
    deps = get_deps()

    try:
        # Find patient
        patients = await deps.repo.execute(
            "SELECT * FROM patients WHERE phone = ?", (phone,), fetch_all=True
        )

        if not patients:
            raise HTTPException(status_code=404, detail="Patient not found")

        patient = patients[0]
        patient_id = patient["patient_id"]

        # Mask phone
        patient["phone_last4"] = phone[-4:] if len(phone) >= 4 else phone
        del patient["phone"]

        # Get family members
        family = await deps.repo.execute(
            "SELECT * FROM family_members WHERE patient_id = ?", (patient_id,), fetch_all=True
        )

        # Get appointments (last 20)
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

        # Enrich appointments
        for apt in appointments:
            doctor = next((d for d in deps.clinic_data.get("doctors", []) if d["id"] == apt["doctor_id"]), None)
            apt["doctor_name"] = doctor.get("name", {}).get("zh", "Unknown") if doctor else "Unknown"

            service = next((s for s in deps.clinic_data.get("services", []) if s["id"] == apt["service_id"]), None)
            apt["service_name"] = service.get("name", {}).get("zh", "Unknown") if service else "Unknown"

        return {"patient": patient, "family": family, "appointments": appointments}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to search patient: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to search patient")


@router.get("/api/staff/doctor/{doctor_id}/appointments")
async def get_doctor_appointments(doctor_id: str, date: str | None = None) -> dict[str, Any]:
    """Get appointments for a specific doctor.

    Args:
        doctor_id: Doctor identifier
        date: Optional date filter (YYYY-MM-DD), defaults to today

    Returns:
        {appointments: [{ref, start, patient_name, phone_last4, service_name, status, ...}]}
    """
    deps = get_deps()

    try:
        target_date = date or clock.now().date().isoformat()

        appointments = await deps.repo.execute(
            """SELECT ref, doctor_id, branch_id, service_id, start, patient_name,
                      phone, patient_id, relation, status, created_by, created_at
               FROM appointments
               WHERE doctor_id = ? AND DATE(start) = ?
               ORDER BY start ASC""",
            (doctor_id, target_date),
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
