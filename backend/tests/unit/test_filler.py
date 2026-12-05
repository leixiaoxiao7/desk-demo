"""Tests for filler phrase feature (§6.4 L4)."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.agent.graph import dispatch_tools
from app.protocol.errors import ErrorCode


class ToolCall:
    """Mock ToolCall for testing."""
    def __init__(self, name: str, arguments: dict, call_id: str = "test"):
        self.name = name
        self.arguments = arguments
        self.id = call_id


@pytest.mark.asyncio
async def test_filler_on_first_tool():
    """Test filler plays once on first non-propose tool when enabled."""
    # Setup
    turn = MagicMock()
    turn.emit = AsyncMock()
    turn.speech = MagicMock()
    turn.speech.say_template = AsyncMock()
    turn.trace = MagicMock()
    turn.trace.spans = []

    deps = MagicMock()
    deps.settings = MagicMock()
    deps.settings.enable_filler = True
    deps.tool_registry = MagicMock()

    # Mock tool implementation
    async def mock_tool_impl(args, turn, deps):
        return {"result": "ok"}

    deps.tool_registry.get_impl = MagicMock(return_value=mock_tool_impl)

    # Call with one tool
    calls = [ToolCall("get_profile", {}, "call1")]
    allowed_tools = ["get_profile"]

    await dispatch_tools(calls, allowed_tools, turn, deps)

    # Assert filler was played exactly once
    turn.speech.say_template.assert_called_once_with("filler_checking", {}, {})


@pytest.mark.asyncio
async def test_filler_not_played_when_disabled():
    """Test filler does not play when enable_filler=False."""
    # Setup
    turn = MagicMock()
    turn.emit = AsyncMock()
    turn.speech = MagicMock()
    turn.speech.say_template = AsyncMock()
    turn.trace = MagicMock()
    turn.trace.spans = []

    deps = MagicMock()
    deps.settings = MagicMock()
    deps.settings.enable_filler = False
    deps.tool_registry = MagicMock()

    async def mock_tool_impl(args, turn, deps):
        return {"result": "ok"}

    deps.tool_registry.get_impl = MagicMock(return_value=mock_tool_impl)

    calls = [ToolCall("get_profile", {}, "call1")]
    allowed_tools = ["get_profile"]

    await dispatch_tools(calls, allowed_tools, turn, deps)

    # Assert filler was NOT played
    turn.speech.say_template.assert_not_called()


@pytest.mark.asyncio
async def test_filler_plays_once_per_turn():
    """Test filler plays only once even with multiple tool calls."""
    # Setup
    turn = MagicMock()
    turn.emit = AsyncMock()
    turn.speech = MagicMock()
    turn.speech.say_template = AsyncMock()
    turn.trace = MagicMock()
    turn.trace.spans = []

    deps = MagicMock()
    deps.settings = MagicMock()
    deps.settings.enable_filler = True
    deps.tool_registry = MagicMock()

    async def mock_tool_impl(args, turn, deps):
        return {"result": "ok"}

    deps.tool_registry.get_impl = MagicMock(return_value=mock_tool_impl)

    # Call with multiple tools
    calls = [
        ToolCall("get_profile", {}, "call1"),
        ToolCall("list_appointments", {}, "call2"),
        ToolCall("check_slots", {}, "call3"),
    ]
    allowed_tools = ["get_profile", "list_appointments", "check_slots"]

    await dispatch_tools(calls, allowed_tools, turn, deps)

    # Assert filler was played exactly once (not three times)
    turn.speech.say_template.assert_called_once_with("filler_checking", {}, {})


@pytest.mark.asyncio
async def test_filler_not_on_propose():
    """Test filler does not play for propose_* actions."""
    # Setup
    turn = MagicMock()
    turn.emit = AsyncMock()
    turn.speech = MagicMock()
    turn.speech.say_template = AsyncMock()
    turn.trace = MagicMock()
    turn.trace.spans = []

    deps = MagicMock()
    deps.settings = MagicMock()
    deps.settings.enable_filler = True
    deps.tool_registry = MagicMock()

    async def mock_tool_impl(args, turn, deps):
        return {"action_id": "act_123", "kind": "book"}

    deps.tool_registry.get_impl = MagicMock(return_value=mock_tool_impl)

    # Call with propose_book
    calls = [ToolCall("propose_book", {}, "call1")]
    allowed_tools = ["propose_book"]

    await dispatch_tools(calls, allowed_tools, turn, deps)

    # Assert filler was NOT played (propose_ tools are terminal)
    turn.speech.say_template.assert_not_called()


@pytest.mark.asyncio
async def test_filler_with_mixed_tools():
    """Test filler plays once with mixed propose and non-propose tools."""
    # Setup
    turn = MagicMock()
    turn.emit = AsyncMock()
    turn.speech = MagicMock()
    turn.speech.say_template = AsyncMock()
    turn.trace = MagicMock()
    turn.trace.spans = []

    deps = MagicMock()
    deps.settings = MagicMock()
    deps.settings.enable_filler = True
    deps.tool_registry = MagicMock()

    call_count = 0

    async def mock_tool_impl(args, turn, deps):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"result": "ok"}
        else:
            return {"action_id": "act_123", "kind": "book"}

    deps.tool_registry.get_impl = MagicMock(return_value=mock_tool_impl)

    # First tool is non-propose, second is propose
    calls = [
        ToolCall("get_profile", {}, "call1"),
        ToolCall("propose_book", {}, "call2"),
    ]
    allowed_tools = ["get_profile", "propose_book"]

    await dispatch_tools(calls, allowed_tools, turn, deps)

    # Assert filler was played once (on first tool, which is non-propose)
    turn.speech.say_template.assert_called_once_with("filler_checking", {}, {})
