"""Tests for SessionRepo."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.domain.repo import Repository
from app.domain.session_repo import SessionRepo


@pytest.fixture
async def repo(tmp_path: Path):
    """Create a temporary test database."""
    db_path = tmp_path / "test.db"
    repo = Repository(db_path)
    await repo.initialize()
    return repo


@pytest.fixture
async def session_repo(repo):
    """Create SessionRepo instance."""
    return SessionRepo(repo)


@pytest.mark.asyncio
async def test_create_session(session_repo):
    """Test creating a new session."""
    session_id = "test_session_1"
    lang_mode = "auto"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, lang_mode, started_at)

    # Verify session was created
    snapshot = await session_repo.load_session(session_id)
    assert snapshot is not None
    assert snapshot.session_id == session_id
    assert snapshot.lang_mode == lang_mode
    assert snapshot.status == "active"
    assert snapshot.patient_id is None
    assert snapshot.messages == []


@pytest.mark.asyncio
async def test_update_session_patient(session_repo, repo):
    """Test updating session's patient_id."""
    session_id = "test_session_2"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create patient first (FK constraint)
    await repo.insert_patient(
        patient_id="P0001",
        phone="+85200000001",
        name_zh="測試",
        name_en=None,
        surname_zh=None,
        surname_en=None,
        preferred_call="測試",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=False,
        created_at=started_at,
    )

    await session_repo.create_session(session_id, "yue", started_at)
    await session_repo.update_session_patient(session_id, "P0001")

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.patient_id == "P0001"


@pytest.mark.asyncio
async def test_update_session_pending(session_repo):
    """Test updating session's pending action."""
    session_id = "test_session_3"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    # Set pending action
    payload = {"doctor_id": "D1", "start": "2026-12-07T10:00:00+08:00"}
    await session_repo.update_session_pending(
        session_id,
        action_id="act_123",
        version=1,
        kind="book",
        status="pending",
        payload_json=json.dumps(payload),
        payload_hash="hash123",
        expires_at="2026-12-07T10:05:00+08:00",
    )

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.pending is not None
    assert snapshot.pending["action_id"] == "act_123"
    assert snapshot.pending["version"] == 1
    assert snapshot.pending["kind"] == "book"
    assert snapshot.pending["payload"] == payload

    # Clear pending
    await session_repo.update_session_pending(
        session_id,
        action_id=None,
        version=None,
        kind=None,
        status=None,
        payload_json=None,
        payload_hash=None,
        expires_at=None,
    )

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.pending is None


@pytest.mark.asyncio
async def test_update_session_status(session_repo):
    """Test updating session status."""
    session_id = "test_session_4"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "en", started_at)

    ended_at = datetime.now(timezone.utc).isoformat()
    await session_repo.update_session_status(session_id, "ended", ended_at)

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.status == "ended"
    assert snapshot.ended_at == ended_at


@pytest.mark.asyncio
async def test_write_message(session_repo):
    """Test writing conversation messages."""
    session_id = "test_session_5"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "yue", started_at)

    # Write user message
    await session_repo.write_message(
        session_id=session_id,
        turn_no=1,
        seq=0,
        role="user",
        text="我想約醫生",
        lang="yue",
        source_labels=None,
        created_at=started_at,
    )

    # Write assistant messages
    await session_repo.write_message(
        session_id=session_id,
        turn_no=1,
        seq=1,
        role="assistant",
        text="好的",
        lang="yue",
        source_labels=["M1"],
        created_at=started_at,
    )

    await session_repo.write_message(
        session_id=session_id,
        turn_no=1,
        seq=2,
        role="assistant",
        text="請問你想約邊個醫生？",
        lang="yue",
        source_labels=[],
        created_at=started_at,
    )

    # Verify messages
    snapshot = await session_repo.load_session(session_id)
    assert len(snapshot.messages) == 3
    assert snapshot.messages[0]["role"] == "user"
    assert snapshot.messages[0]["text"] == "我想約醫生"
    assert snapshot.messages[0]["turn_no"] == 1
    assert snapshot.messages[0]["seq"] == 0
    assert snapshot.messages[1]["role"] == "assistant"
    assert snapshot.messages[1]["source_labels"] == ["M1"]
    assert snapshot.messages[2]["source_labels"] == []


@pytest.mark.asyncio
async def test_write_event(session_repo):
    """Test writing session events."""
    session_id = "test_session_6"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    # Write patient_identified event
    await session_repo.write_event(
        session_id=session_id,
        turn_no=2,
        event_type="patient_identified",
        payload={"patient_id": "P0001", "name": "張三"},
        created_at=started_at,
    )

    # Write action_proposed event
    await session_repo.write_event(
        session_id=session_id,
        turn_no=3,
        event_type="action_proposed",
        payload={"action_id": "act_456", "kind": "book"},
        created_at=started_at,
    )

    # Verify events through get_session_detail
    detail = await session_repo.get_session_detail(session_id)
    assert detail is not None
    assert len(detail["events"]) == 2
    assert detail["events"][0]["event_type"] == "patient_identified"
    assert json.loads(detail["events"][0]["payload_json"])["patient_id"] == "P0001"


@pytest.mark.asyncio
async def test_update_session_langs(session_repo):
    """Test updating session language fields."""
    session_id = "test_session_7"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)
    await session_repo.update_session_langs(session_id, "yue", "yue")

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.last_user_lang == "yue"
    assert snapshot.last_reply_lang == "yue"


@pytest.mark.asyncio
async def test_update_session_last_turn(session_repo):
    """Test updating session's last_turn_at."""
    session_id = "test_session_8"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "yue", started_at)

    last_turn = datetime.now(timezone.utc).isoformat()
    await session_repo.update_session_last_turn(session_id, last_turn)

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.last_turn_at == last_turn


@pytest.mark.asyncio
async def test_update_session_staff(session_repo):
    """Test updating session staff fields."""
    session_id = "test_session_9"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "en", started_at)
    await session_repo.update_session_staff(
        session_id, staff_note="需要跟进", tags=["urgent", "follow-up"]
    )

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.staff_note == "需要跟进"
    assert snapshot.tags == ["urgent", "follow-up"]


@pytest.mark.asyncio
async def test_list_sessions(session_repo):
    """Test listing sessions with filtering."""
    # Create multiple sessions
    for i in range(5):
        session_id = f"test_session_list_{i}"
        started_at = datetime.now(timezone.utc).isoformat()
        await session_repo.create_session(session_id, "auto", started_at)

        # Set different statuses
        if i < 2:
            await session_repo.update_session_status(session_id, "ended", started_at)
        elif i == 2:
            await session_repo.update_session_status(session_id, "handoff", None)

    # List all sessions
    all_sessions = await session_repo.list_sessions(limit=10)
    assert len(all_sessions) >= 5

    # List only active sessions
    active_sessions = await session_repo.list_sessions(status="active", limit=10)
    assert len(active_sessions) >= 2

    # List only ended sessions
    ended_sessions = await session_repo.list_sessions(status="ended", limit=10)
    assert len(ended_sessions) >= 2


@pytest.mark.asyncio
async def test_get_session_detail(session_repo, repo):
    """Test getting complete session detail."""
    session_id = "test_session_detail"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "yue", started_at)

    # Add messages
    await session_repo.write_message(
        session_id, 1, 0, "user", "你好", "yue", None, started_at
    )

    # Add event
    await session_repo.write_event(
        session_id, 1, "patient_identified", {"patient_id": "P0001"}, started_at
    )

    # Add trace
    await repo.execute(
        "INSERT INTO traces (turn_id, session_id, created_at, json) VALUES (?, ?, ?, ?)",
        (f"{session_id}_1", session_id, started_at, '{"turn_no": 1}'),
    )

    # Add handoff
    await repo.execute(
        """INSERT INTO handoffs (id, session_id, reason, transcript_excerpt, created_at, status)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (f"{session_id}_h1", session_id, "test", "test excerpt", started_at, "open"),
    )

    # Get detail
    detail = await session_repo.get_session_detail(session_id)
    assert detail is not None
    assert detail["session"]["session_id"] == session_id
    assert len(detail["messages"]) == 1
    assert len(detail["events"]) == 1
    assert len(detail["traces"]) == 1
    assert len(detail["handoffs"]) == 1


@pytest.mark.asyncio
async def test_load_nonexistent_session(session_repo):
    """Test loading a session that doesn't exist."""
    snapshot = await session_repo.load_session("nonexistent_session")
    assert snapshot is None


@pytest.mark.asyncio
async def test_write_message_failure_does_not_raise(session_repo):
    """Test that write_message logs error but doesn't raise on failure."""
    # Try to write message for non-existent session (FK constraint violation)
    # Should log error but not raise
    await session_repo.write_message(
        session_id="nonexistent",
        turn_no=1,
        seq=0,
        role="user",
        text="test",
        lang="en",
        source_labels=None,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    # Test passes if no exception is raised
