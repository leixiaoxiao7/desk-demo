"""HTTP API endpoints per §13.6."""
from __future__ import annotations

import json
import logging
from pathlib import Path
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


@router.get("/api/eval/results")
async def list_eval_results() -> dict[str, Any]:
    """List available evaluation result files.

    Returns:
        {results: [{filename, timestamp, provider, total, passed, pass_rate}]}
    """
    results_dir = Path(__file__).parent.parent.parent / "evalset" / "results"

    if not results_dir.exists():
        return {"results": []}

    result_files = []
    for file_path in results_dir.glob("*.json"):
        try:
            data = json.loads(file_path.read_text())
            result_files.append({
                "filename": file_path.name,
                "timestamp": data.get("timestamp", 0),
                "provider": data.get("provider", "unknown"),
                "set": data.get("set", "text"),
                "total": data.get("total", 0),
                "passed": data.get("passed", 0),
                "pass_rate": data.get("passed", 0) / data.get("total", 1) if data.get("total") else 0,
            })
        except Exception as e:
            logger.warning(f"Failed to read {file_path}: {e}")
            continue

    # Sort by timestamp descending
    result_files.sort(key=lambda x: x["timestamp"], reverse=True)

    return {"results": result_files}


@router.get("/api/eval/results/{filename}")
async def get_eval_result(filename: str) -> dict[str, Any]:
    """Get detailed evaluation result.

    Args:
        filename: Result filename (e.g., 'mock_1234567890.json')

    Returns:
        Full evaluation result JSON

    Raises:
        HTTPException: 404 if file not found
    """
    results_dir = Path(__file__).parent.parent.parent / "evalset" / "results"
    file_path = results_dir / filename

    # Security: prevent directory traversal
    if not file_path.resolve().is_relative_to(results_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Result file {filename} not found")

    try:
        data = json.loads(file_path.read_text())
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read result file: {e}")


@router.get("/api/eval/latest")
async def get_latest_eval() -> dict[str, Any]:
    """Get the most recent evaluation result.

    Returns:
        Latest evaluation result JSON, or empty dict if none exist
    """
    results_list = await list_eval_results()
    if not results_list["results"]:
        return {}

    latest_filename = results_list["results"][0]["filename"]
    return await get_eval_result(latest_filename)
