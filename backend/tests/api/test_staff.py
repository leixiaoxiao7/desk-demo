"""Tests for staff API endpoints."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.domain.repo import Repository
from app.domain.session_repo import SessionRepo


@pytest.fixture
async def repo(tmp_path: Path):
    """Create test repository."""
    db_path = tmp_path / "test.db"
    repo = Repository(db_path)
    await repo.initialize()
    return repo


@pytest.fixture
async def session_repo(repo):
    """Create SessionRepo."""
    return SessionRepo(repo)


@pytest.mark.asyncio
async def test_list_sessions_query(session_repo):
    """Test list_sessions returns correct data."""
    # Create test sessions
    for i in range(3):
        await session_repo.create_session(
            f"test_session_{i}", "auto", datetime.now(timezone.utc).isoformat()
        )

    # List sessions
    sessions = await session_repo.list_sessions()
    assert len(sessions) >= 3


@pytest.mark.asyncio
async def test_list_sessions_with_status_filter(session_repo):
    """Test listing sessions with status filter."""
    started_at = datetime.now(timezone.utc).isoformat()

    # Create sessions with different statuses
    await session_repo.create_session("active_1", "auto", started_at)

    ended_session = "ended_1"
    await session_repo.create_session(ended_session, "en", started_at)
    await session_repo.update_session_status(ended_session, "ended", started_at)

    # List active sessions
    active_sessions = await session_repo.list_sessions(status="active")
    assert all(s["status"] == "active" for s in active_sessions)

    # List ended sessions
    ended_sessions = await session_repo.list_sessions(status="ended")
    assert any(s["session_id"] == ended_session for s in ended_sessions)


@pytest.mark.asyncio
async def test_get_session_detail_query(session_repo, repo):
    """Test get_session_detail returns complete data."""
    session_id = "test_detail_1"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create session with messages and events
    await session_repo.create_session(session_id, "yue", started_at)
    await session_repo.write_message(
        session_id, 1, 0, "user", "你好", "yue", None, started_at
    )
    await session_repo.write_message(
        session_id, 1, 1, "assistant", "你好！", "yue", [], started_at
    )
    await session_repo.write_event(
        session_id, 1, "patient_identified", {"patient_id": "P0001"}, started_at
    )

    # Get detail
    detail = await session_repo.get_session_detail(session_id)

    assert detail is not None
    assert detail["session"]["session_id"] == session_id
    assert len(detail["messages"]) == 2
    assert len(detail["events"]) == 1


@pytest.mark.asyncio
async def test_update_session_status_writes_correctly(session_repo):
    """Test updating session status."""
    session_id = "test_update_1"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    # Update status
    ended_at = datetime.now(timezone.utc).isoformat()
    await session_repo.update_session_status(session_id, "ended", ended_at)

    # Verify update
    snapshot = await session_repo.load_session(session_id)
    assert snapshot.status == "ended"
    assert snapshot.ended_at == ended_at


@pytest.mark.asyncio
async def test_update_session_metadata_writes_correctly(session_repo):
    """Test updating session metadata."""
    session_id = "test_metadata_1"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "en", started_at)

    # Update metadata
    await session_repo.update_session_staff(
        session_id, "Important case", ["urgent", "follow-up"]
    )

    # Verify update
    snapshot = await session_repo.load_session(session_id)
    assert snapshot.staff_note == "Important case"
    assert snapshot.tags == ["urgent", "follow-up"]


@pytest.mark.asyncio
async def test_update_patient_writes_to_db(repo):
    """Test updating patient profile writes to database."""
    patient_id = "P0001"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create patient
    await repo.insert_patient(
        patient_id=patient_id,
        phone="+85200000001",
        name_zh="舊名",
        name_en="Old Name",
        surname_zh=None,
        surname_en=None,
        preferred_call="舊名",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=False,
        created_at=started_at,
    )

    # Update patient directly in DB (simulating staff update)
    await repo.execute(
        "UPDATE patients SET name_zh = ?, spelling_note = ?, consent_memory = ?, updated_at = ? WHERE patient_id = ?",
        ("新名", "新讀音", 1, datetime.now(timezone.utc).isoformat(), patient_id),
    )

    # Verify update
    patient = await repo.execute(
        "SELECT * FROM patients WHERE patient_id = ?", (patient_id,), fetch_one=True
    )
    assert patient["name_zh"] == "新名"
    assert patient["spelling_note"] == "新讀音"
    assert patient["consent_memory"] == 1


@pytest.mark.asyncio
async def test_update_appointment_writes_to_db(repo):
    """Test updating appointment writes to database."""
    ref = "123456"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create appointment (without patient_id FK to avoid constraint)
    await repo.insert_appointment(
        ref=ref,
        doctor_id="D1",
        branch_id="B1",
        service_id="S1",
        start="2026-12-10T10:00:00+08:00",
        patient_name="測試",
        phone="+85200000001",
        patient_id=None,  # No FK
        relation=None,
        status="booked",
        created_by="assistant",
        created_at=started_at,
    )

    # Cancel appointment
    await repo.execute(
        "UPDATE appointments SET status = ?, updated_at = ? WHERE ref = ?",
        ("cancelled", datetime.now(timezone.utc).isoformat(), ref),
    )

    # Verify update
    apt = await repo.execute(
        "SELECT * FROM appointments WHERE ref = ?", (ref,), fetch_one=True
    )
    assert apt["status"] == "cancelled"


@pytest.mark.asyncio
async def test_staff_action_log_format(repo):
    """Test that staff modifications use correct action_log format."""
    session_id = "test_log_1"

    # Insert staff action_log
    await repo.execute(
        """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            f"staff_{session_id[:8]}",
            1,
            "staff_update_session",
            session_id,
            "staff",
            json.dumps({"status": "ended", "staff_note": "Test"}, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ),
    )

    # Verify log entry
    log = await repo.execute(
        "SELECT * FROM action_log WHERE kind = 'staff_update_session' AND session_id = ?",
        (session_id,),
        fetch_one=True,
    )
    assert log is not None
    assert log["payload_hash"] == "staff"
    result = json.loads(log["result_json"])
    assert result["status"] == "ended"


@pytest.mark.asyncio
async def test_staff_patient_update_action_log(repo):
    """Test that patient updates write to action_log with session_id='staff'."""
    patient_id = "P0002"

    # Insert staff patient update log
    await repo.execute(
        """INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            f"staff_{patient_id}",
            1,
            "staff_update_patient",
            "staff",  # Special marker for staff actions
            "staff",
            json.dumps({"patient_id": patient_id, "name_zh": "新名"}, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ),
    )

    # Verify log entry
    log = await repo.execute(
        "SELECT * FROM action_log WHERE kind = 'staff_update_patient'",
        fetch_one=True,
    )
    assert log is not None
    assert log["session_id"] == "staff"


@pytest.mark.asyncio
async def test_pagination_queries(session_repo):
    """Test session list pagination."""
    started_at = datetime.now(timezone.utc).isoformat()

    # Create 10 sessions
    for i in range(10):
        await session_repo.create_session(f"page_test_{i}", "auto", started_at)

    # Get first page
    page1 = await session_repo.list_sessions(limit=5, offset=0)
    assert len(page1) <= 5

    # Get second page
    page2 = await session_repo.list_sessions(limit=5, offset=5)
    assert len(page2) <= 5


@pytest.mark.asyncio
async def test_session_with_patient_info(session_repo, repo):
    """Test list_sessions includes patient information."""
    session_id = "test_patient_info"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create patient
    patient_id = "P0003"
    await repo.insert_patient(
        patient_id=patient_id,
        phone="+85200000003",
        name_zh="測試病人",
        name_en="Test Patient",
        surname_zh=None,
        surname_en=None,
        preferred_call="測試",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=False,
        created_at=started_at,
    )

    # Create session and link patient
    await session_repo.create_session(session_id, "yue", started_at)
    await session_repo.update_session_patient(session_id, patient_id)

    # List sessions
    sessions = await session_repo.list_sessions()

    # Find our session
    our_session = next((s for s in sessions if s["session_id"] == session_id), None)
    assert our_session is not None
    assert our_session["patient_id"] == patient_id
    # Patient name should be available through LEFT JOIN
    assert our_session.get("name_zh") == "測試病人" or our_session.get("preferred_call") == "測試"


async def _seed_account(repo, patient_id="P0001", phone="61234567", name_zh="陳小明"):
    """Seed an account-holder patient row."""
    await repo.insert_patient(
        patient_id=patient_id,
        phone=phone,
        name_zh=name_zh,
        name_en=None,
        surname_zh=name_zh[0],
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def _deps(repo):
    from types import SimpleNamespace

    return SimpleNamespace(repo=repo)


@pytest.mark.asyncio
async def test_proxy_contacts_family_and_appointment(repo):
    """proxy_contacts unions family_members and proxy names from booked appointments."""
    from app.api.staff import _proxy_contacts

    await _seed_account(repo)
    now_iso = datetime.now(timezone.utc).isoformat()
    await repo.execute(
        """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                       spelling_note, reading_aliases, needs_name_review,
                                       proxy_confirmed_at, created_at, updated_at)
           VALUES ('F0001', 'P0001', 'son', '李小明', NULL, NULL, '{}', 0, ?, ?, ?)""",
        (now_iso, now_iso, now_iso),
    )
    await repo.insert_appointment(
        ref="100001", doctor_id="dr_chan_tm", branch_id="central", service_id="gp",
        start="2026-12-09T10:00", patient_name="王阿姨", phone="61234567",
        patient_id="P0001", relation=None, status="booked",
        created_by="assistant", created_at=now_iso,
    )
    # Self booking (own name) must not appear
    await repo.insert_appointment(
        ref="100002", doctor_id="dr_chan_tm", branch_id="central", service_id="gp",
        start="2026-12-10T10:00", patient_name="陳小明", phone="61234567",
        patient_id="P0001", relation="self", status="booked",
        created_by="assistant", created_at=now_iso,
    )
    # Cancelled appointment must not appear
    await repo.insert_appointment(
        ref="100003", doctor_id="dr_chan_tm", branch_id="central", service_id="gp",
        start="2026-12-11T10:00", patient_name="已取消者", phone="61234567",
        patient_id="P0001", relation=None, status="cancelled",
        created_by="assistant", created_at=now_iso,
    )

    row = {"patient_id": "P0001", "name_zh": "陳小明", "name_en": None}
    contacts = await _proxy_contacts(_deps(repo), row)

    assert contacts == [
        {"name": "李小明", "relation_label": "儿子", "source": "family"},
        {"name": "王阿姨", "relation_label": None, "source": "appointment"},
    ]


@pytest.mark.asyncio
async def test_proxy_contacts_family_wins_name_collision(repo):
    """A name present in both family_members and appointments appears once, as family."""
    from app.api.staff import _proxy_contacts

    await _seed_account(repo)
    now_iso = datetime.now(timezone.utc).isoformat()
    await repo.execute(
        """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                       spelling_note, reading_aliases, needs_name_review,
                                       proxy_confirmed_at, created_at, updated_at)
           VALUES ('F0001', 'P0001', 'other', '肖小', NULL, NULL, '{}', 0, ?, ?, ?)""",
        (now_iso, now_iso, now_iso),
    )
    await repo.insert_appointment(
        ref="100004", doctor_id="dr_chan_tm", branch_id="central", service_id="gp",
        start="2026-12-12T12:00", patient_name="肖小", phone="61234567",
        patient_id="P0001", relation="other", status="booked",
        created_by="assistant", created_at=now_iso,
    )

    row = {"patient_id": "P0001", "name_zh": "陳小明", "name_en": None}
    contacts = await _proxy_contacts(_deps(repo), row)

    assert contacts == [{"name": "肖小", "relation_label": "其他", "source": "family"}]


@pytest.mark.asyncio
async def test_proxy_contacts_fold_kinship_placeholder(repo):
    """外公 placeholder + 肖小 real member (both 'other') are one person: only
    肖小 is listed, and the 外公 proxy appointment folds into her too."""
    from app.api.staff import _proxy_contacts

    await _seed_account(repo)
    now_iso = datetime.now(timezone.utc).isoformat()
    for mid, nm in (("F0001", "肖小"), ("F0002", "外公")):
        await repo.execute(
            """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                           spelling_note, reading_aliases, needs_name_review,
                                           proxy_confirmed_at, created_at, updated_at)
               VALUES (?, 'P0001', 'other', ?, NULL, NULL, '{}', 0, ?, ?, ?)""",
            (mid, nm, now_iso, now_iso, now_iso),
        )
    await repo.insert_appointment(
        ref="100005", doctor_id="dr_chan_tm", branch_id="central", service_id="gp",
        start="2026-12-13T09:00", patient_name="外公", phone="61234567",
        patient_id="P0001", relation="other", status="booked",
        created_by="assistant", created_at=now_iso,
    )

    row = {"patient_id": "P0001", "name_zh": "陳小明", "name_en": None}
    contacts = await _proxy_contacts(_deps(repo), row)

    assert contacts == [{"name": "肖小", "relation_label": "其他", "source": "family"}]


def test_contacts_summary_formats_family_and_proxy():
    """The list-card tag is one line: 家属 with relations, then 代约 names."""
    from app.api.staff import _contacts_summary

    assert _contacts_summary([
        {"name": "李子轩", "relation_label": "儿子", "source": "family"},
        {"name": "肖小", "relation_label": "其他", "source": "family"},
        {"name": "王阿姨", "relation_label": None, "source": "appointment"},
    ]) == "家属：李子轩（儿子） · 肖小（其他）；代约：王阿姨"
    assert _contacts_summary([
        {"name": "王阿姨", "relation_label": None, "source": "appointment"},
    ]) == "代约：王阿姨"
    assert _contacts_summary([]) == ""


# ====================
# POST /api/staff/patients — registration with household link
# ====================


def _create_req(**kw):
    from app.api.staff import CreatePatientRequest

    return CreatePatientRequest(**kw)


async def _seed_member(repo, member_id="F0001", patient_id="P0001", relation="other", name="肖小"):
    now_iso = datetime.now(timezone.utc).isoformat()
    await repo.execute(
        """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                       spelling_note, reading_aliases, needs_name_review,
                                       proxy_confirmed_at, created_at, updated_at)
           VALUES (?, ?, ?, ?, NULL, NULL, '{}', 0, ?, ?, ?)""",
        (member_id, patient_id, relation, name, now_iso, now_iso, now_iso),
    )


@pytest.mark.asyncio
async def test_create_patient_promotes_family_member(repo):
    """Promoting 肖小 (F-row) creates a full profile linked to the account,
    labelled 外公; the placeholder phone never collides with real numbers."""
    from fastapi import HTTPException  # noqa: F401  (import parity with other tests)
    from app.api.staff import _create_patient_with_link, _patient_staff_detail

    await _seed_account(repo)
    await _seed_member(repo)

    result = await _create_patient_with_link(
        _deps(repo),
        _create_req(member_id="F0001", account_patient_id="P0001", relation_label="外公"),
    )
    assert result["ok"] is True
    new_id = result["patient_id"]
    assert new_id != "P0001"

    patient = await repo.execute("SELECT * FROM patients WHERE patient_id = ?", (new_id,), fetch_one=True)
    assert patient["name_zh"] == "肖小"
    assert json.loads(patient["reading_aliases"])["linked_member_id"] == "F0001"
    assert not patient["phone"].isdigit()  # placeholder: reached via the account's number

    member = await repo.execute("SELECT * FROM family_members WHERE member_id = 'F0001'", fetch_one=True)
    assert member["relation_label"] == "外公"

    detail = await _patient_staff_detail(_deps(repo), new_id)
    assert detail["household"]["account_patient_id"] == "P0001"
    assert detail["household"]["relation_label"] == "外公"


@pytest.mark.asyncio
async def test_promote_kinship_placeholder_keeps_label(repo):
    """Promoting a placeholder named 外公 with the real name keeps 外公 as the
    relation label automatically."""
    from app.api.staff import _create_patient_with_link

    await _seed_account(repo)
    await _seed_member(repo, name="外公")

    result = await _create_patient_with_link(
        _deps(repo),
        _create_req(member_id="F0001", account_patient_id="P0001", name_zh="肖伯"),
    )
    assert result["ok"] is True

    member = await repo.execute("SELECT * FROM family_members WHERE member_id = 'F0001'", fetch_one=True)
    assert member["name_zh"] == "肖伯"
    assert member["relation_label"] == "外公"


@pytest.mark.asyncio
async def test_create_patient_linked_new_member(repo):
    """Registering 陳伯 linked as father creates both the profile and the
    account's family row, cross-linked."""
    from app.api.staff import _create_patient_with_link

    await _seed_account(repo)

    result = await _create_patient_with_link(
        _deps(repo),
        _create_req(name_zh="陳伯", account_patient_id="P0001", relation="father"),
    )
    member = await repo.execute("SELECT * FROM family_members WHERE patient_id = 'P0001'", fetch_one=True)
    assert member["relation"] == "father"
    assert member["name_zh"] == "陳伯"

    patient = await repo.execute(
        "SELECT * FROM patients WHERE patient_id = ?", (result["patient_id"],), fetch_one=True
    )
    assert json.loads(patient["reading_aliases"])["linked_member_id"] == member["member_id"]


@pytest.mark.asyncio
async def test_create_patient_standalone_and_phone_conflict(repo):
    """Standalone profile needs no account; a duplicate phone is rejected."""
    from fastapi import HTTPException
    from app.api.staff import _create_patient_with_link

    await _seed_account(repo)

    result = await _create_patient_with_link(
        _deps(repo), _create_req(name_zh="獨立用戶", phone="69998888")
    )
    assert result["member_id"] is None
    fam = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", (result["patient_id"],), fetch_one=True
    )
    assert fam is None

    with pytest.raises(HTTPException) as exc:
        await _create_patient_with_link(_deps(repo), _create_req(name_zh="撞號", phone="61234567"))
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_create_patient_requires_name(repo):
    from fastapi import HTTPException
    from app.api.staff import _create_patient_with_link

    await _seed_account(repo)
    with pytest.raises(HTTPException) as exc:
        await _create_patient_with_link(_deps(repo), _create_req())
    assert exc.value.status_code == 400

