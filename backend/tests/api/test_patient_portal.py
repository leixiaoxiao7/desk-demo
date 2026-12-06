"""Tests for the patient portal read API."""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.http import get_patient_appointments, get_patient_profile
from app.domain.repo import Repository
from app.memory.profile_store import ProfileStore

CLINIC_DATA = {
    "doctors": [{"id": "dr_chen_wei", "name": {"yue": "陳偉醫生", "zh": "陈伟医生"}}],
    "branches": [
        {
            "id": "mongkok",
            "name": {"yue": "旺角分店", "zh": "旺角分店"},
            "address": {"yue": "旺角示範道 18 號", "zh": "旺角示范道 18 号"},
        }
    ],
    "services": [{"id": "gp", "name": {"yue": "普通科", "zh": "普通科"}}],
}


@pytest.fixture
async def deps(tmp_path: Path, monkeypatch):
    """Deps backed by a temp database with one patient and two appointments."""
    repo = Repository(tmp_path / "test.db")
    await repo.initialize()

    now = datetime.now(timezone.utc).isoformat()
    await repo.insert_patient(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        name_en="Lee Mei Yi",
        surname_zh="李",
        surname_en="Lee",
        preferred_call="李太",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=now,
    )
    await repo.insert_family_member(
        member_id="F0001",
        patient_id="P0002",
        relation="son",
        name_zh="李子軒",
        name_en="Lee Tsz Hin",
        spelling_note=None,
        reading_aliases={},
        proxy_confirmed_at="2026-11-20T10:00",
        created_at=now,
    )
    # One future booking made by the agent, one cancelled in the past.
    await repo.insert_appointment(
        ref="334455",
        doctor_id="dr_chen_wei",
        branch_id="mongkok",
        service_id="gp",
        start="2099-12-10T14:00",
        patient_name="李美儀",
        phone="92345678",
        patient_id="P0002",
        relation="self",
        status="booked",
        created_by="assistant",
        created_at=now,
    )
    await repo.insert_appointment(
        ref="445566",
        doctor_id="dr_chen_wei",
        branch_id="mongkok",
        service_id="gp",
        start="2000-01-02T09:00",
        patient_name="李子軒",
        phone="92345678",
        patient_id="P0002",
        relation="son",
        status="cancelled",
        created_by="seed",
        created_at=now,
    )

    fake_deps = SimpleNamespace(
        repo=repo,
        profile_store=ProfileStore(repo),
        clinic_data=CLINIC_DATA,
    )
    monkeypatch.setattr("app.deps.get_deps", lambda: fake_deps)
    return fake_deps


@pytest.mark.asyncio
async def test_profile_returns_record_family_and_stats(deps):
    """Profile exposes the patient record, family and appointment counts."""
    profile = await get_patient_profile("P0002")

    assert profile["preferred_call"] == "李太"
    assert profile["name_zh"] == "李美儀"
    assert profile["lang_pref"] == "yue"
    assert profile["consent_memory"] is True
    # Only the last 4 digits stay readable.
    assert profile["phone_masked"] == "****5678"
    assert profile["family"] == [
        {
            "relation": "son",
            "name_zh": "李子軒",
            "name_en": "Lee Tsz Hin",
            "proxy_confirmed": True,
        }
    ]
    assert profile["stats"] == {"upcoming": 1, "past": 0, "cancelled": 1}


@pytest.mark.asyncio
async def test_appointments_resolve_clinic_names_and_upcoming_flag(deps):
    """Rows carry display names, the booking source and an upcoming flag."""
    items = (await get_patient_appointments("P0002"))["items"]

    assert [item["ref"] for item in items] == ["445566", "334455"]

    cancelled, upcoming = items
    assert cancelled["status"] == "cancelled"
    assert cancelled["is_upcoming"] is False
    assert cancelled["relation"] == "son"
    assert cancelled["created_by"] == "seed"

    assert upcoming["is_upcoming"] is True
    assert upcoming["created_by"] == "assistant"
    assert upcoming["doctor_name"] == "陈伟医生"
    assert upcoming["branch_name"] == "旺角分店"
    assert upcoming["service_name"] == "普通科"
    assert upcoming["branch_address"] == "旺角示范道 18 号"


@pytest.mark.asyncio
async def test_unknown_patient_returns_404(deps):
    """An unknown id is a 404 on both endpoints, not an empty portal."""
    for endpoint in (get_patient_profile, get_patient_appointments):
        with pytest.raises(HTTPException) as excinfo:
            await endpoint("P9999")
        assert excinfo.value.status_code == 404
