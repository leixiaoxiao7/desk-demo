"""End-to-end for the production failure (2026-12-07 call): booking a body
check for the caller's husband 李大 — a family member NOT in the confirmed
profile — died with TOOL_ARGS_INVALID on every attempt. The booking SOP tells
the LLM to book such visits as for_whom="other" with just a name (the caller
cannot recite the third party's phone), and not to pass phone for self/family
bookings; the tool layer rejected exactly those arg shapes, the turn hit
max_rounds, and the caller heard "系统暂时有点问题，请再试一次".
"""
from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
async def live_deps(tmp_path: Path):
    """Real deps wired to a temp DB (eval-harness pattern, mock providers)."""
    import app.config
    import app.deps

    old_settings = app.config.settings
    test_settings = old_settings.model_copy()
    test_settings.db_path = str(tmp_path / "test.db")
    app.config.settings = test_settings
    app.deps._deps = None
    try:
        deps = app.deps.get_deps()
        await deps.repo.initialize()
        yield deps
    finally:
        app.config.settings = old_settings
        app.deps._deps = None


def _turn(reply_lang: str, session):
    async def _emit(*args, **kwargs):
        return None

    return SimpleNamespace(emit=_emit, reply_lang=reply_lang, session=session)


async def _seed_caller(deps) -> str:
    """Insert the caller 李太; returns patient_id."""
    from app import clock

    await deps.repo.insert_patient(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        name_en=None,
        surname_zh="李",
        surname_en=None,
        preferred_call="李太",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )
    return "P0002"


def _session(patient_id: str, slot: str) -> SimpleNamespace:
    return SimpleNamespace(
        session_id=f"test_{uuid.uuid4().hex[:8]}",
        patient_id=patient_id,
        offered_slots={("dr_lam_ht", slot)},
    )


@pytest.mark.asyncio
async def test_book_for_husband_not_in_profile(live_deps):
    """for_whom='other' + name only (the SOP shape) must propose and book,
    with the caller as the contact and a canonical slot string."""
    from app.agent.tools import ToolRegistry

    deps = live_deps
    patient_id = await _seed_caller(deps)
    caller = await deps.profile_store.get_context(patient_id)

    session = _session(patient_id, "2099-01-15T09:30")
    result = await ToolRegistry()._propose_booking(
        {
            "doctor": "林曉彤",
            "slot_start": "2099-01-15T09:30:00+08:00",  # tz-aware, as returned by find_available_slots
            "service_id": "body_check",
            "for_whom": "other",
            "patient_name": "李大",
        },
        _turn("zh", session),
        deps,
    )
    assert result["kind"] == "book"

    pending = deps.action_service.get_pending(session.session_id)
    assert pending is not None
    assert pending.payload["patient_name"] == "李大"
    assert pending.payload["phone"] == caller.phone  # caller is the contact
    assert pending.payload["relation"] is None
    assert pending.payload["start"] == "2099-01-15T09:30"  # canonical

    await deps.action_service.confirm(
        session, pending.action_id, pending.version, pending.payload_hash
    )
    row = await deps.repo.execute(
        "SELECT * FROM appointments WHERE doctor_id = ? AND start = ?",
        ("dr_lam_ht", "2099-01-15T09:30"),
        fetch_one=True,
    )
    assert row is not None
    assert row["patient_name"] == "李大"
    assert row["phone"] == caller.phone
    assert row["status"] == "booked"


@pytest.mark.asyncio
async def test_book_family_explicit_name_defaults_relation(live_deps):
    """for_whom='family' + explicit name + no relation books as a generic
    family contact instead of raising TOOL_ARGS_INVALID."""
    from app.agent.tools import ToolRegistry

    deps = live_deps
    patient_id = await _seed_caller(deps)
    caller = await deps.profile_store.get_context(patient_id)

    session = _session(patient_id, "2099-01-15T09:30")
    await ToolRegistry()._propose_booking(
        {
            "doctor": "林曉彤",
            "slot_start": "2099-01-15T09:30",
            "service_id": "body_check",
            "for_whom": "family",
            "patient_name": "李大",
        },
        _turn("zh", session),
        deps,
    )
    pending = deps.action_service.get_pending(session.session_id)
    assert pending is not None
    assert pending.payload["patient_name"] == "李大"
    assert pending.payload["relation"] == "other"
    assert pending.payload["phone"] == caller.phone


@pytest.mark.asyncio
async def test_propose_rejects_garbage_slot_start(live_deps):
    """An unparseable slot_start is a clean TOOL_ARGS_INVALID, not a crash."""
    from app.agent.tools import ToolRegistry
    from app.protocol.errors import DomainError

    deps = live_deps
    patient_id = await _seed_caller(deps)
    session = _session(patient_id, "2099-01-15T09:30")
    with pytest.raises(DomainError) as exc:
        await ToolRegistry()._propose_booking(
            {
                "doctor": "林曉彤",
                "slot_start": "下星期四早上",
                "service_id": "body_check",
                "for_whom": "other",
                "patient_name": "李大",
            },
            _turn("zh", session),
            deps,
        )
    assert exc.value.code == "TOOL_ARGS_INVALID"
