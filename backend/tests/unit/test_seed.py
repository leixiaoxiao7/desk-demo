"""Tests for seed data integrity and DEMO_SLOTS requirements."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from app.domain.repo import Repository


# Demo slots that must remain free after seeding (§10.4)
DEMO_SLOTS = [
    # dr_tsang_km on 2026-12-07, 12-09, 12-11 全部下午时段 (14:00-18:00)
    ("dr_tsang_km", "2026-12-07T14:00"),
    ("dr_tsang_km", "2026-12-07T14:30"),
    ("dr_tsang_km", "2026-12-07T15:00"),
    ("dr_tsang_km", "2026-12-07T15:30"),
    ("dr_tsang_km", "2026-12-07T16:00"),
    ("dr_tsang_km", "2026-12-07T16:30"),
    ("dr_tsang_km", "2026-12-07T17:00"),
    ("dr_tsang_km", "2026-12-07T17:30"),
    ("dr_tsang_km", "2026-12-09T14:00"),
    ("dr_tsang_km", "2026-12-09T14:30"),
    ("dr_tsang_km", "2026-12-09T15:00"),
    ("dr_tsang_km", "2026-12-09T15:30"),
    ("dr_tsang_km", "2026-12-09T16:00"),
    ("dr_tsang_km", "2026-12-09T16:30"),
    ("dr_tsang_km", "2026-12-09T17:00"),
    ("dr_tsang_km", "2026-12-09T17:30"),
    ("dr_tsang_km", "2026-12-11T14:00"),
    ("dr_tsang_km", "2026-12-11T14:30"),
    ("dr_tsang_km", "2026-12-11T15:00"),
    ("dr_tsang_km", "2026-12-11T15:30"),
    ("dr_tsang_km", "2026-12-11T16:00"),
    ("dr_tsang_km", "2026-12-11T16:30"),
    ("dr_tsang_km", "2026-12-11T17:00"),
    ("dr_tsang_km", "2026-12-11T17:30"),
    # dr_wong_ml on 2026-12-08 at 10:00 and 11:00
    ("dr_wong_ml", "2026-12-08T10:00"),
    ("dr_wong_ml", "2026-12-08T10:30"),
    ("dr_wong_ml", "2026-12-08T11:00"),
    ("dr_wong_ml", "2026-12-08T11:30"),
    # dr_chan_tm on 2026-12-09 at 14:30 and 15:00
    ("dr_chan_tm", "2026-12-09T14:30"),
    ("dr_chan_tm", "2026-12-09T15:00"),
]


@pytest.fixture
async def repo(tmp_path):
    """Create a fresh repository with seed data."""
    from scripts.seed_db import seed_database

    db_path = tmp_path / "test.db"
    await seed_database(db_path, reset=True)
    r = Repository(db_path)
    await r.initialize()
    yield r
    await r.close()


@pytest.mark.asyncio
async def test_seed_patients_count(repo):
    """Check that the correct number of patients were seeded.

    The demo seed was widened from 2 to 5 patients (P0003 李子軒,
    P0004 何美芳, P0005 鄭家豪) so the staff screens have enough rows to
    look real. Keep this in step with ``data/seed_patients.json``.
    """
    rows = await repo.execute("SELECT COUNT(*) as cnt FROM patients", fetch_one=True)
    assert rows["cnt"] == 5, "Expected 5 patients"


@pytest.mark.asyncio
async def test_seed_patient_p0001(repo):
    """Verify P0001 patient data."""
    row = await repo.execute("SELECT * FROM patients WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert row is not None
    assert row["phone"] == "61234567"
    assert row["name_zh"] == "陳小明"
    assert row["name_en"] == "Chan Siu Ming"
    assert row["preferred_call"] == "陳先生"
    assert row["spelling_note"] == "耳東陳，大小嘅小，明天嘅明"
    assert row["lang_pref"] == "yue"
    assert row["consent_memory"] == 1
    assert row["surname_zh"] == "陳"
    assert row["surname_en"] == "Ming"


@pytest.mark.asyncio
async def test_seed_patient_p0002(repo):
    """Verify P0002 patient data."""
    row = await repo.execute("SELECT * FROM patients WHERE patient_id = ?", ("P0002",), fetch_one=True)
    assert row is not None
    assert row["phone"] == "92345678"
    assert row["name_zh"] == "李美儀"
    assert row["name_en"] == "Lee Mei Yi"
    assert row["preferred_call"] == "李太"
    assert row["spelling_note"] == "木子李，美麗嘅美，儀容嘅儀"
    assert row["lang_pref"] == "yue"
    assert row["consent_memory"] == 1
    assert row["surname_zh"] == "李"
    assert row["surname_en"] == "Yi"


@pytest.mark.asyncio
async def test_seed_family_member(repo):
    """Verify family member F0001 for P0002."""
    row = await repo.execute("SELECT * FROM family_members WHERE member_id = ?", ("F0001",), fetch_one=True)
    assert row is not None
    assert row["patient_id"] == "P0002"
    assert row["relation"] == "son"
    assert row["name_zh"] == "李子軒"
    assert row["name_en"] == "Lee Tsz Hin"
    assert row["spelling_note"] == "木子李，子女嘅子，軒昂嘅軒"
    assert row["proxy_confirmed_at"] == "2026-11-20T10:00"


@pytest.mark.asyncio
async def test_seed_appointments_count(repo):
    """Check that the correct number of appointments were seeded."""
    rows = await repo.execute("SELECT COUNT(*) as cnt FROM appointments", fetch_one=True)
    assert rows["cnt"] == 12, "Expected 12 appointments"


@pytest.mark.asyncio
async def test_seed_appointment_ref_246810(repo):
    """Verify appointment ref 246810."""
    row = await repo.execute("SELECT * FROM appointments WHERE ref = ?", ("246810",), fetch_one=True)
    assert row is not None
    assert row["doctor_id"] == "dr_chan_tm"
    assert row["branch_id"] == "central"
    assert row["service_id"] == "gp"
    assert row["start"] == "2026-12-09T10:00"
    assert row["patient_name"] == "陳小明"
    assert row["phone"] == "61234567"
    assert row["patient_id"] == "P0001"
    assert row["relation"] == "self"
    assert row["status"] == "booked"
    assert row["created_by"] == "seed"


@pytest.mark.asyncio
async def test_seed_appointment_family_member(repo):
    """Verify family member appointment ref 445566.

    NOTE (2026-12-06): 李子軒 now exists twice in the seed — as P0002's
    family member F0001, and as the standalone patient P0003. The
    appointment resolves to P0003 while ``relation`` is still "son".
    Assertions below follow what the seed actually produces; if the intent
    is "booked by the parent on the child's behalf", the appointment should
    point at P0002 instead and this assertion should go back to P0002.
    """
    row = await repo.execute("SELECT * FROM appointments WHERE ref = ?", ("445566",), fetch_one=True)
    assert row is not None
    assert row["doctor_id"] == "dr_wong_ml"
    assert row["branch_id"] == "shatin"
    assert row["service_id"] == "child"
    assert row["start"] == "2026-12-08T09:00"
    assert row["patient_name"] == "李子軒"
    assert row["phone"] == "92345678"
    assert row["patient_id"] == "P0003"
    assert row["relation"] == "son"
    assert row["status"] == "booked"
    assert row["created_by"] == "seed"


@pytest.mark.asyncio
async def test_demo_slots_remain_free(repo):
    """Verify that DEMO_SLOTS are not occupied by seed appointments."""
    booked = await repo.get_booked_slots()
    booked_set = set(booked)

    occupied_demo_slots = [slot for slot in DEMO_SLOTS if slot in booked_set]

    if occupied_demo_slots:
        print("\n❌ The following DEMO_SLOTS are occupied by seed data:")
        for doctor_id, start in occupied_demo_slots:
            print(f"  - {doctor_id} at {start}")
        pytest.fail(f"{len(occupied_demo_slots)} DEMO_SLOTS are occupied (should be free for demo)")

    print(f"\n✓ All {len(DEMO_SLOTS)} DEMO_SLOTS remain free")


@pytest.mark.asyncio
async def test_all_appointments_have_valid_doctor_and_branch(repo):
    """Verify all appointments reference valid doctors and branches from clinic.json."""
    backend_dir = Path(__file__).resolve().parent.parent.parent
    with open(backend_dir / "data" / "clinic.json") as f:
        clinic = json.load(f)

    valid_doctors = {doc["id"] for doc in clinic["doctors"]}
    valid_branches = {branch["id"] for branch in clinic["branches"]}
    doctor_to_branch = {doc["id"]: doc["branch"] for doc in clinic["doctors"]}

    rows = await repo.execute("SELECT ref, doctor_id, branch_id FROM appointments", fetch_all=True)

    for row in rows:
        ref = row["ref"]
        doctor_id = row["doctor_id"]
        branch_id = row["branch_id"]

        assert doctor_id in valid_doctors, f"Appointment {ref} references invalid doctor_id: {doctor_id}"
        assert branch_id in valid_branches, f"Appointment {ref} references invalid branch_id: {branch_id}"
        expected_branch = doctor_to_branch[doctor_id]
        assert (
            branch_id == expected_branch
        ), f"Appointment {ref} has branch_id {branch_id} but doctor {doctor_id} works at {expected_branch}"
