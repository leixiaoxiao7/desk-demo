"""HTTP API endpoints per §13.6."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from app.observability.trace import Trace

logger = logging.getLogger(__name__)

router = APIRouter()

# In-memory trace storage (simplified - production would use a database)
_traces: dict[str, Trace] = {}


@router.get("/api/traces")
async def list_traces(limit: int = 50) -> dict[str, Any]:
    """List recent traces.

    Args:
        limit: Max number of traces to return (default 50)

    Returns:
        {traces: [{turn_id, session_id, turn_no, skill, metrics, flags, error_code}]}
    """
    # Sort by turn_id descending (most recent first)
    sorted_traces = sorted(_traces.values(), key=lambda t: t.turn_id, reverse=True)[:limit]

    summaries = []
    for t in sorted_traces:
        summaries.append({
            "turn_id": t.turn_id,
            "session_id": t.session_id,
            "turn_no": t.turn_no,
            "skill": t.route.get("skill") if t.route else None,
            "route_method": t.route.get("method") if t.route else None,
            "metrics": t.metrics,
            "tokens": t.tokens,
            "flags": t.flags,
            "error_code": t.error_code,
        })

    return {"traces": summaries}


@router.get("/api/traces/{turn_id}")
async def get_trace(turn_id: str) -> Trace:
    """Get full trace for a specific turn.

    Args:
        turn_id: Turn ID

    Returns:
        Full Trace object

    Raises:
        HTTPException: 404 if trace not found
    """
    trace = _traces.get(turn_id)
    if not trace:
        raise HTTPException(status_code=404, detail=f"Trace {turn_id} not found")

    return trace


def store_trace(trace: Trace) -> None:
    """Store trace in memory (called from background task).

    Args:
        trace: Trace to store
    """
    _traces[trace.turn_id] = trace

    # Keep only last 1000 traces
    if len(_traces) > 1000:
        # Remove oldest
        sorted_ids = sorted(_traces.keys())
        for old_id in sorted_ids[:-1000]:
            del _traces[old_id]
