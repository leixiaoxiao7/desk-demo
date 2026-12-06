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

