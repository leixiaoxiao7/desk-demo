"""Integration test for session persistence during a turn."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.repo import Repository
from app.domain.session_repo import SessionRepo
from app.runtime.session import SessionRuntime, SessionState
from app.runtime.turn import AudioInput, TextInput, TurnPipeline
from app.runtime.outbox import Outbox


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


@pytest.fixture
def mock_deps(session_repo):
    """Create mock dependencies."""
    deps = MagicMock()
    deps.session_repo = session_repo
    deps.settings = MagicMock()
    deps.settings.asr_hints_limit = 10
    deps.settings.use_langgraph = False
    deps.asr = MagicMock()
    deps.asr.transcribe = AsyncMock(return_value=MagicMock(text="你好", lang="yue", confidence=0.9))
    deps.asr.supports_auto_lang = True
    deps.asr.supports_hints = False
    deps.tts = MagicMock()
    deps.tts.synthesize = AsyncMock(return_value=b"audio")
    deps.llm = MagicMock()
    deps.guard = MagicMock()
    deps.guard.check = MagicMock(return_value=None)
    deps.profile_store = MagicMock()
    deps.soft_memory = MagicMock()
    deps.action_service = MagicMock()
    deps.router = MagicMock()
    deps.skill_registry = MagicMock()
    deps.tool_registry = MagicMock()
    deps.knowledge_index = None
    deps.repo = session_repo.repo
    return deps


@pytest.mark.asyncio
async def test_session_created_on_start(session_repo):
    """Test that session is created in DB when SessionRuntime starts."""
    session_id = "test_session_1"
    lang_mode = "auto"
    started_at = datetime.now(timezone.utc).isoformat()

    # Simulate session creation (like ws.py does)
    await session_repo.create_session(session_id, lang_mode, started_at)

    # Verify session exists
    snapshot = await session_repo.load_session(session_id)
    assert snapshot is not None
    assert snapshot.session_id == session_id
    assert snapshot.lang_mode == lang_mode


@pytest.mark.asyncio
async def test_messages_written_during_turn(session_repo, repo):
    """Test that user and assistant messages are written during a turn."""
    session_id = "test_session_2"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create session
    await session_repo.create_session(session_id, "yue", started_at)

    # Simulate turn: write user message
    await session_repo.write_message(
        session_id=session_id,
        turn_no=1,
        seq=0,
        role="user",
        text="你好",
        lang="yue",
        source_labels=None,
        created_at=started_at,
    )

    # Simulate turn: write assistant messages
    await session_repo.write_message(
        session_id=session_id,
        turn_no=1,
        seq=1,
        role="assistant",
        text="你好！我可以幫你約醫生。",
        lang="yue",
        source_labels=[],
        created_at=started_at,
    )

    # Update last_turn_at
    await session_repo.update_session_last_turn(session_id, started_at)

    # Verify messages
    snapshot = await session_repo.load_session(session_id)
    assert len(snapshot.messages) == 2
    assert snapshot.messages[0]["role"] == "user"
    assert snapshot.messages[0]["text"] == "你好"
    assert snapshot.messages[1]["role"] == "assistant"
    assert snapshot.last_turn_at == started_at


@pytest.mark.asyncio
async def test_trace_written_to_db(session_repo, repo):
    """Test that traces are written to database."""
    session_id = "test_session_3"
    turn_id = f"{session_id}_1"
    started_at = datetime.now(timezone.utc).isoformat()

    # Create session
    await session_repo.create_session(session_id, "en", started_at)

    # Write trace
    trace_json = '{"turn_no": 1, "metrics": {}, "flags": []}'
    await repo.execute(
        """INSERT INTO traces (turn_id, session_id, created_at, json)
           VALUES (?, ?, ?, ?)""",
        (turn_id, session_id, started_at, trace_json),
    )

    # Verify trace
    trace = await repo.execute(
        "SELECT * FROM traces WHERE turn_id = ?", (turn_id,), fetch_one=True
    )
    assert trace is not None
    assert trace["session_id"] == session_id


@pytest.mark.asyncio
async def test_write_message_failure_does_not_block(session_repo):
    """Test that write_message failures are logged but don't raise exceptions."""
    # Try to write message for nonexistent session (FK violation)
    # Should log error but not raise
    await session_repo.write_message(
        session_id="nonexistent_session",
        turn_no=1,
        seq=0,
        role="user",
        text="test",
        lang="en",
        source_labels=None,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    # Test passes if no exception raised


@pytest.mark.asyncio
async def test_message_ordering(session_repo):
    """Test that messages maintain correct order."""
    session_id = "test_session_4"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "auto", started_at)

    # Write messages out of order
    await session_repo.write_message(
        session_id, 1, 2, "assistant", "Third", "en", [], started_at
    )
    await session_repo.write_message(
        session_id, 1, 0, "user", "First", "en", None, started_at
    )
    await session_repo.write_message(
        session_id, 1, 1, "assistant", "Second", "en", [], started_at
    )

    # Verify order
    snapshot = await session_repo.load_session(session_id)
    assert len(snapshot.messages) == 3
    assert snapshot.messages[0]["text"] == "First"
    assert snapshot.messages[1]["text"] == "Second"
    assert snapshot.messages[2]["text"] == "Third"


@pytest.mark.asyncio
async def test_action_event_written(session_repo):
    """Test that action events are written."""
    session_id = "test_session_5"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "yue", started_at)

    # Write action_proposed event
    await session_repo.write_event(
        session_id=session_id,
        turn_no=None,
        event_type="action_proposed",
        payload={"action_id": "A123456", "kind": "book"},
        created_at=started_at,
    )

    # Verify event
    detail = await session_repo.get_session_detail(session_id)
    assert len(detail["events"]) == 1
    assert detail["events"][0]["event_type"] == "action_proposed"


@pytest.mark.asyncio
async def test_session_last_turn_updated(session_repo):
    """Test that session's last_turn_at is updated after each turn."""
    session_id = "test_session_6"
    started_at = datetime.now(timezone.utc).isoformat()

    await session_repo.create_session(session_id, "en", started_at)

    # First turn
    turn1_time = datetime.now(timezone.utc).isoformat()
    await session_repo.update_session_last_turn(session_id, turn1_time)

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.last_turn_at == turn1_time

    # Second turn
    await asyncio.sleep(0.01)  # Small delay
    turn2_time = datetime.now(timezone.utc).isoformat()
    await session_repo.update_session_last_turn(session_id, turn2_time)

    snapshot = await session_repo.load_session(session_id)
    assert snapshot.last_turn_at == turn2_time
    assert snapshot.last_turn_at != turn1_time
