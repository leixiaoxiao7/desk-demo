"""Backup executor per §7.12 — matches LangGraph behavior without the library."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.agent.graph import agent, finalize, load_context, route, tools

if TYPE_CHECKING:
    from app.agent.state import GraphState

logger = logging.getLogger(__name__)


async def run_without_langgraph(state: "GraphState", config: dict) -> "GraphState":
    """Execute graph nodes sequentially per §7.12.

    Matches LangGraph outcomes on scripted tests.

    Args:
        state: Initial GraphState
        config: Config dict with configurable.turn and configurable.deps

    Returns:
        Final GraphState after all nodes complete
    """
    # Load context
    updates = await load_context(state, config)
    state = {**state, **updates}

    # Route
    updates = await route(state, config)
    state = {**state, **updates}

    # If terminal from route, skip to finalize
    if not state.get("terminal"):
        # Agent loop
        while True:
            # Agent node
            updates = await agent(state, config)
            state = {**state, **updates}

            # If no tool calls, break
            if not state.get("last_calls"):
                break

            # Tools node
            updates = await tools(state, config)
            state = {**state, **updates}

            # If terminal from tools, break
            if state.get("terminal"):
                break

    # Finalize
    updates = await finalize(state, config)
    state = {**state, **updates}

    return state
