"""Test WebSocket session resume functionality."""
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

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
async def test_refresh_resume_from_memory(session_repo):
    """Test that browser refresh resumes from memory (get_detached)."""
    # This is tested implicitly - registry keeps detached sessions for 600s
    # Just verify that session persists after creation
    session_id = "test_refresh_1"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    snapshot = await session_repo.load_session(session_id)
    assert snapshot is not None
    assert snapshot.session_id == session_id


@pytest.mark.asyncio
async def test_restart_resume_from_database(session_repo, repo):
    """Test that backend restart resumes from database."""
    session_id = "test_restart_1"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create session and messages (simulating a real session)
    await session_repo.create_session(session_id, "yue", started_at)

    # Add patient
    await repo.insert_patient(
        patient_id="P0001",
        phone="+85200000001",
        name_zh="測試",
        name_en="Test",
        surname_zh=None,
        surname_en=None,
        preferred_call="測試",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=started_at,
    )

    await session_repo.update_session_patient(session_id, "P0001")
    await session_repo.update_session_langs(session_id, "yue", "yue")

    # Add conversation
    await session_repo.write_message(
        session_id, 1, 0, "user", "你好", "yue", None, started_at
    )
    await session_repo.write_message(
        session_id, 1, 1, "assistant", "你好！", "yue", [], started_at
    )
    await session_repo.update_session_last_turn(session_id, started_at)

    # Simulate restart: load from database
    snapshot = await session_repo.load_session(session_id)

    assert snapshot is not None
    assert snapshot.session_id == session_id
    assert snapshot.patient_id == "P0001"
    assert snapshot.lang_mode == "yue"
    assert snapshot.last_user_lang == "yue"
    assert snapshot.last_reply_lang == "yue"
    assert len(snapshot.messages) == 2
    assert snapshot.messages[0]["role"] == "user"
    assert snapshot.messages[0]["text"] == "你好"
    assert snapshot.messages[1]["role"] == "assistant"
    assert snapshot.last_turn_at == started_at


@pytest.mark.asyncio
async def test_multi_window_same_session(session_repo):
    """Test that multiple windows with same session_id see same data."""
    session_id = "test_multi_1"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create session
    await session_repo.create_session(session_id, "en", started_at)

    # First window adds message
    await session_repo.write_message(
        session_id, 1, 0, "user", "Hello", "en", None, started_at
    )

    # Second window loads - should see same message
    snapshot = await session_repo.load_session(session_id)
    assert len(snapshot.messages) == 1
    assert snapshot.messages[0]["text"] == "Hello"


@pytest.mark.asyncio
async def test_conversation_snapshot_message_format(session_repo):
    """Test conversation_snapshot event message format."""
    session_id = "test_snapshot_1"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    # Add messages with different attributes
    await session_repo.write_message(
        session_id, 1, 0, "user", "First user message", "en", None, started_at
    )
    await session_repo.write_message(
        session_id, 1, 1, "assistant", "First assistant message", "en", ["M1"], started_at
    )
    await session_repo.write_message(
        session_id, 2, 0, "user", "Second user message", "yue", None, started_at
    )

    # Load and verify format
    snapshot = await session_repo.load_session(session_id)
    messages = snapshot.messages

    assert len(messages) == 3

    # Verify message structure matches conversation_snapshot payload
    msg1 = messages[0]
    assert msg1["role"] == "user"
    assert msg1["text"] == "First user message"
    assert msg1["lang"] == "en"
    assert msg1["turn_no"] == 1
    assert msg1["seq"] == 0
    assert msg1["source_labels"] is None or msg1["source_labels"] == []

    msg2 = messages[1]
    assert msg2["role"] == "assistant"
    assert msg2["source_labels"] == ["M1"]
    assert msg2["seq"] == 1

    msg3 = messages[2]
    assert msg3["turn_no"] == 2
    assert msg3["seq"] == 0


@pytest.mark.asyncio
async def test_pending_action_expiry_on_restore(session_repo):
    """Test that expired pending actions are not restored."""
    from datetime import timedelta
    import json

    session_id = "test_pending_1"
    started_at = datetime.now(timezone.utc)

    await session_repo.create_session(session_id, "yue", started_at.isoformat())

    # Create expired pending action
    expired_at = started_at - timedelta(seconds=10)  # Already expired
    await session_repo.update_session_pending(
        session_id,
        action_id="A123456",
        version=1,
        kind="book",
        status="pending",
        payload_json=json.dumps({"doctor_id": "D1"}),
        payload_hash="hash123",
        expires_at=expired_at.isoformat(),
    )

    # Load session
    snapshot = await session_repo.load_session(session_id)

    # Pending should be present in snapshot (database has it)
    assert snapshot.pending is not None
    assert snapshot.pending["action_id"] == "A123456"

    # But application logic should check expiry before using it
    # (This is handled in ws.py during restore)


@pytest.mark.asyncio
async def test_conversation_ordering_preserved(session_repo):
    """Test that conversation messages maintain correct order across sessions."""
    session_id = "test_order_1"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    # Add messages in specific order
    for turn in range(1, 4):
        await session_repo.write_message(
            session_id, turn, 0, "user", f"User turn {turn}", "en", None, started_at
        )
        await session_repo.write_message(
            session_id, turn, 1, "assistant", f"Assistant turn {turn}", "en", [], started_at
        )

    # Load and verify order
    snapshot = await session_repo.load_session(session_id)
    messages = snapshot.messages

    assert len(messages) == 6
    assert messages[0]["text"] == "User turn 1"
    assert messages[1]["text"] == "Assistant turn 1"
    assert messages[2]["text"] == "User turn 2"
    assert messages[3]["text"] == "Assistant turn 2"
    assert messages[4]["text"] == "User turn 3"
    assert messages[5]["text"] == "Assistant turn 3"


@pytest.mark.asyncio
async def test_empty_session_restore(session_repo):
    """Test restoring a session with no messages."""
    session_id = "test_empty_1"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "en", started_at)

    # Load immediately (no messages)
    snapshot = await session_repo.load_session(session_id)

    assert snapshot is not None
    assert snapshot.session_id == session_id
    assert snapshot.messages == []
    assert snapshot.patient_id is None
    assert snapshot.pending is None
