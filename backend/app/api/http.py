"""HTTP API endpoints per §13.6."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from app.observability.trace import Trace

logger = logging.getLogger(__name__)

router = APIRouter()

# In-memory trace storage (simplified - production would use a database)
_traces: dict[str, Trace] = {}


def _clinic_display_name(entry: dict[str, Any], fallback: str, lang: str = "yue") -> str:
    """Display name from clinic.json `name: {yue, en, zh}`.

    Legacy flat `name_zh` / `name_en` keys are accepted if present.
    """
    names = entry.get("name") if isinstance(entry.get("name"), dict) else {}
    return (
        names.get(lang)
        or names.get("yue")
        or names.get("zh")
        or names.get("en")
        or entry.get("name_zh")
        or entry.get("name_en")
        or fallback
    )


@router.get("/api/traces")
async def list_traces(limit: int = 50) -> dict[str, Any]:
    """List recent traces.

    Args:
        limit: Max number of traces to return (default 50)

    Returns:
        {traces: [{turn_id, session_id, turn_no, skill, metrics, flags, error_code}]}
    """
    # Sort by turn_id descending (most recent first)
    sorted_traces = sorted(_traces.values(), key=lambda t: t.turn_id, reverse=True)[:limit]

    summaries = []
    for t in sorted_traces:
        summaries.append({
            "turn_id": t.turn_id,
            "session_id": t.session_id,
            "turn_no": t.turn_no,
            "skill": t.route.get("skill") if t.route else None,
            "route_method": t.route.get("method") if t.route else None,
            "metrics": t.metrics,
            "tokens": t.tokens,
            "flags": t.flags,
            "error_code": t.error_code,
        })

    return {"traces": summaries}


@router.get("/api/traces/{turn_id}")
async def get_trace(turn_id: str) -> Trace:
    """Get full trace for a specific turn.

    Args:
        turn_id: Turn ID

    Returns:
        Full Trace object

    Raises:
        HTTPException: 404 if trace not found
    """
    trace = _traces.get(turn_id)
    if not trace:
        raise HTTPException(status_code=404, detail=f"Trace {turn_id} not found")

    return trace


def store_trace(trace: Trace) -> None:
    """Store trace in memory (called from background task).

    Args:
        trace: Trace to store
    """
    _traces[trace.turn_id] = trace

    # Keep only last 1000 traces
    if len(_traces) > 1000:
        # Remove oldest
        sorted_ids = sorted(_traces.keys())
        for old_id in sorted_ids[:-1000]:
            del _traces[old_id]


@router.get("/api/eval/results")
async def list_eval_results() -> dict[str, Any]:
    """List available evaluation result files.

    Returns:
        {results: [{filename, timestamp, provider, total, passed, pass_rate}]}
    """
    results_dir = Path(__file__).parent.parent.parent / "evalset" / "results"

    if not results_dir.exists():
        return {"results": []}

    result_files = []
    for file_path in results_dir.glob("*.json"):
        try:
            data = json.loads(file_path.read_text())
            result_files.append({
                "filename": file_path.name,
                "timestamp": data.get("timestamp", 0),
                "provider": data.get("provider", "unknown"),
                "set": data.get("set", "text"),
                "total": data.get("total", 0),
                "passed": data.get("passed", 0),
                "pass_rate": data.get("passed", 0) / data.get("total", 1) if data.get("total") else 0,
            })
        except Exception as e:
            logger.warning(f"Failed to read {file_path}: {e}")
            continue

    # Sort by timestamp descending
    result_files.sort(key=lambda x: x["timestamp"], reverse=True)

    return {"results": result_files}


@router.get("/api/eval/results/{filename}")
async def get_eval_result(filename: str) -> dict[str, Any]:
    """Get detailed evaluation result.

    Args:
        filename: Result filename (e.g., 'mock_1234567890.json')

    Returns:
        Full evaluation result JSON

    Raises:
        HTTPException: 404 if file not found
    """
    results_dir = Path(__file__).parent.parent.parent / "evalset" / "results"
    file_path = results_dir / filename

    # Security: prevent directory traversal
    if not file_path.resolve().is_relative_to(results_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Result file {filename} not found")

    try:
        data = json.loads(file_path.read_text())
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read result file: {e}")


@router.get("/api/eval/latest")
async def get_latest_eval() -> dict[str, Any]:
    """Get the most recent evaluation result.

    Returns:
        Latest evaluation result JSON, or empty dict if none exist
    """
    results_list = await list_eval_results()
    if not results_list["results"]:
        return {}

    latest_filename = results_list["results"][0]["filename"]
    return await get_eval_result(latest_filename)


@router.get("/api/staff/overview")
async def get_staff_overview() -> dict[str, Any]:
    """Get staff overview: handoffs, appointments, and names to review per §13.6.

    Returns:
        {
            handoffs: [{id, reason, transcript_excerpt, created_at, status}],
            appointments_today: [{ref, patient_name, phone_last4, doctor_name, start_time, service_name}],
            names_to_review: [{patient_id, name, phone_last4}]
        }
    """
    from app.deps import get_deps
    from datetime import datetime

    deps = get_deps()

    # Get handoffs
    handoffs = await deps.repo.list_handoffs(limit=50)

    # Get today's ISO date
    now = datetime.now()
    today_iso = now.strftime("%Y-%m-%d")

    # Get today's assistant appointments
    appts_raw = await deps.repo.list_today_assistant_appointments(today_iso)

    # Build appointments_today with doctor/service names and phone_last4
    appointments_today = []
    for appt in appts_raw:
        # Find doctor name (clinic.json stores name.{yue,en,zh}, not name_zh)
        doctor_name = appt["doctor_id"]
        for doc in deps.clinic_data.get("doctors", []):
            if doc.get("id") == appt["doctor_id"]:
                doctor_name = _clinic_display_name(doc, appt["doctor_id"])
                break

        # Find service name
        service_name = appt["service_id"]
        for svc in deps.clinic_data.get("services", []):
            if svc.get("id") == appt["service_id"]:
                service_name = _clinic_display_name(svc, appt["service_id"])
                break

        # Extract last 4 digits of phone
        phone = appt.get("phone", "")
        phone_last4 = phone[-4:] if len(phone) >= 4 else phone

        appointments_today.append({
            "ref": appt["ref"],
            "patient_name": appt["patient_name"],
            "phone_last4": phone_last4,
            "doctor_name": doctor_name,
            "start_time": appt["start"],
            "service_name": service_name,
        })

    # Get names to review from patients and family_members
    names_to_review = []

    # Patients needing review
    patients_to_review = await deps.repo.execute(
        "SELECT patient_id, name_zh, phone FROM patients WHERE needs_name_review = 1",
        fetch_all=True
    )
    for patient in patients_to_review:
        phone = patient.get("phone", "")
        phone_last4 = phone[-4:] if len(phone) >= 4 else phone
        names_to_review.append({
            "patient_id": patient["patient_id"],
            "name": patient.get("name_zh", ""),
            "phone_last4": phone_last4,
        })

    # Family members needing review
    family_to_review = await deps.repo.execute(
        """SELECT fm.member_id as patient_id, fm.name_zh, p.phone
           FROM family_members fm
           JOIN patients p ON fm.patient_id = p.patient_id
           WHERE fm.needs_name_review = 1""",
        fetch_all=True
    )
    for member in family_to_review:
        phone = member.get("phone", "")
        phone_last4 = phone[-4:] if len(phone) >= 4 else phone
        names_to_review.append({
            "patient_id": member["patient_id"],
            "name": member.get("name_zh", ""),
            "phone_last4": phone_last4,
        })

    return {
        "handoffs": handoffs,
        "appointments_today": appointments_today,
        "names_to_review": names_to_review,
    }


@router.patch("/api/staff/handoffs/{handoff_id}")
async def update_handoff_status(handoff_id: str, body: dict[str, str]) -> dict[str, Any]:
    """Update handoff status.

    Args:
        handoff_id: Handoff ID
        body: {"status": "open" | "resolved"}

    Returns:
        {"ok": true}

    Raises:
        HTTPException: 400 if invalid status, 404 if handoff not found
    """
    from app.deps import get_deps

    status = body.get("status")
    if status not in ("open", "resolved"):
        raise HTTPException(status_code=400, detail="Invalid status")

    deps = get_deps()

    # Check if handoff exists
    handoff = await deps.repo.execute(
        "SELECT id FROM handoffs WHERE id = ?",
        (handoff_id,),
        fetch_one=True
    )
    if not handoff:
        raise HTTPException(status_code=404, detail="Handoff not found")

    # Update status
    await deps.repo.update_handoff_status(handoff_id, status)

    return {"ok": True}


@router.get("/api/kb")
async def get_kb_info() -> dict[str, Any]:
    """Get knowledge base info per §13.6.

    Returns:
        {files: [{doc_id, title, chunks: n}], loaded: bool}
    """
    from app.deps import get_deps

    deps = get_deps()
    kb = deps.knowledge_index

    if kb is None or kb.chunks is None:
        return {"files": [], "loaded": False}

    # Build files list from chunks
    files_dict: dict[str, dict] = {}
    for chunk in kb.chunks:
        doc_id = chunk.get("doc_id", "unknown")
        title = chunk.get("title", "Unknown")

        if doc_id not in files_dict:
            files_dict[doc_id] = {"doc_id": doc_id, "title": title, "chunks": 0}

        files_dict[doc_id]["chunks"] += 1

    return {"files": list(files_dict.values()), "loaded": True}


# ==================== Patient portal ====================

# The portal is Simplified Chinese; clinic.json carries yue/en/zh labels.
_PORTAL_LANG = "zh"


def _mask_phone(phone: str | None) -> str | None:
    """Keep the last 4 digits so the patient can recognise their own number."""
    if not phone:
        return None
    if len(phone) <= 4:
        return phone
    return f"{'*' * (len(phone) - 4)}{phone[-4:]}"


def _clinic_address(entry: dict[str, Any]) -> str | None:
    """Branch address from clinic.json `address: {yue, en, zh}`."""
    address = entry.get("address") if isinstance(entry.get("address"), dict) else {}
    return address.get(_PORTAL_LANG) or address.get("yue") or address.get("en")


def _now_slot() -> str:
    """Now in the same format as `appointments.start` ("2026-12-09T10:00")."""
    from app import clock

    return clock.now().strftime("%Y-%m-%dT%H:%M")


async def _require_patient(patient_id: str):
    """Load the patient context or raise 404."""
    from app.deps import get_deps

    deps = get_deps()
    context = await deps.profile_store.get_context(patient_id)
    if not context:
        raise HTTPException(status_code=404, detail="Patient not found")
    return deps, context


@router.get("/api/patient/{patient_id}")
async def get_patient_profile(patient_id: str) -> dict[str, Any]:
    """Patient portal profile: record, family and appointment counts.

    Returns:
        {patient_id, preferred_call, name_zh, name_en, phone_masked, lang_pref,
         consent_memory, family: [...], stats: {upcoming, past, cancelled}}
    """
    deps, context = await _require_patient(patient_id)

    appointments = deps.repo.query_appointments(patient_id=patient_id)
    booked = [a for a in appointments if a.get("status") == "booked"]
    now_slot = _now_slot()

    return {
        "patient_id": context.patient_id,
        "preferred_call": context.preferred_call,
        "name_zh": context.name_zh,
        "name_en": context.name_en,
        "phone_masked": _mask_phone(context.phone),
        "lang_pref": context.lang_pref,
        "consent_memory": context.consent_memory,
        "family": [
            {
                "relation": member.relation,
                "name_zh": member.name_zh,
                "name_en": member.name_en,
                "proxy_confirmed": bool(member.proxy_confirmed_at),
            }
            for member in context.family
        ],
        "stats": {
            "upcoming": sum(1 for a in booked if a.get("start", "") >= now_slot),
            "past": sum(1 for a in booked if a.get("start", "") < now_slot),
            "cancelled": sum(1 for a in appointments if a.get("status") == "cancelled"),
        },
    }


@router.get("/api/patient/{patient_id}/appointments")
async def get_patient_appointments(patient_id: str) -> dict[str, Any]:
    """Patient portal appointment list, ordered by start time.

    Covers the patient's own bookings and the ones they made for family
    (`relation`), both seeded and assistant-created (`created_by`).

    Returns:
        {items: [{ref, start, status, created_by, relation, patient_name,
                  doctor_name, branch_name, service_name, branch_address,
                  is_upcoming}]}
    """
    deps, _ = await _require_patient(patient_id)

    clinic = deps.clinic_data or {}
    doctors = {d.get("id"): d for d in clinic.get("doctors", [])}
    branches = {b.get("id"): b for b in clinic.get("branches", [])}
    services = {s.get("id"): s for s in clinic.get("services", [])}
    now_slot = _now_slot()

    items = []
    for appt in deps.repo.query_appointments(patient_id=patient_id, order_by="start"):
        doctor_id = appt.get("doctor_id", "")
        branch_id = appt.get("branch_id", "")
        service_id = appt.get("service_id", "")
        branch = branches.get(branch_id, {})
        start = appt.get("start", "")
        status = appt.get("status", "booked")

        items.append({
            "ref": appt.get("ref", ""),
            "start": start,
            "status": status,
            "created_by": appt.get("created_by", "seed"),
            "relation": appt.get("relation"),
            "patient_name": appt.get("patient_name", ""),
            "doctor_name": _clinic_display_name(
                doctors.get(doctor_id, {}), doctor_id, _PORTAL_LANG
            ),
            "branch_name": _clinic_display_name(branch, branch_id, _PORTAL_LANG),
            "service_name": _clinic_display_name(
                services.get(service_id, {}), service_id, _PORTAL_LANG
            ),
            "branch_address": _clinic_address(branch),
            "is_upcoming": status == "booked" and start >= now_slot,
        })

    return {"items": items}
