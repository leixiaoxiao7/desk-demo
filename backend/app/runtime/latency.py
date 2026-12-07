"""In-memory latency samples for the staff metrics panel.

Keeps the last 100 completed turns. The published total is speech-end to the
first TTS chunk (说完 → 首块音频). Barge-in samples are recorded separately so
a turn that both speaks and is interrupted is not counted twice.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_MAX_SAMPLES = 100
recent_turns: list[dict[str, Any]] = []
_barge_in_ms: list[float] = []


def record_completed_turn(turn_no: int, timings: dict[str, float]) -> None:
    """Keep one finished turn and print its latency breakdown when complete."""
    recent_turns.append({"turn_no": turn_no, "timings": timings})
    if len(recent_turns) > _MAX_SAMPLES:
        recent_turns.pop(0)
    _log_breakdown(turn_no, timings)


def note_barge_in(server_ms: float) -> None:
    """Record server time from receiving barge_in through sending clear_audio."""
    _barge_in_ms.append(server_ms)
    if len(_barge_in_ms) > _MAX_SAMPLES:
        _barge_in_ms.pop(0)


def reset_latency_samples() -> None:
    recent_turns.clear()
    _barge_in_ms.clear()


def percentile(data: list[float], p: float) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    index = int(len(sorted_data) * p)
    return sorted_data[min(index, len(sorted_data) - 1)]


def latency_stats() -> dict[str, Any]:
    """P50/P95 over the last 50 voice turns and barge-in samples."""
    breakdown: dict[str, list[float]] = {
        "asr": [],
        "llm": [],
        "tts": [],
        "total": [],
    }

    for sample in recent_turns[-50:]:
        t = sample["timings"]
        if "speech_end" not in t or "tts_first_chunk" not in t:
            continue
        if "asr_finalized" in t:
            breakdown["asr"].append((t["asr_finalized"] - t["speech_end"]) * 1000)
        if "asr_finalized" in t and "llm_first_token" in t:
            breakdown["llm"].append((t["llm_first_token"] - t["asr_finalized"]) * 1000)
        if "llm_first_token" in t:
            breakdown["tts"].append((t["tts_first_chunk"] - t["llm_first_token"]) * 1000)
        breakdown["total"].append((t["tts_first_chunk"] - t["speech_end"]) * 1000)

    barge = _barge_in_ms[-50:]

    def rnd(values: list[float], p: float) -> float:
        return round(percentile(values, p), 1)

    return {
        "total": {
            "p50_ms": rnd(breakdown["total"], 0.5),
            "p95_ms": rnd(breakdown["total"], 0.95),
            "sample_count": len(breakdown["total"]),
        },
        "breakdown": {
            "asr_p50": rnd(breakdown["asr"], 0.5),
            "llm_p50": rnd(breakdown["llm"], 0.5),
            "tts_p50": rnd(breakdown["tts"], 0.5),
        },
        "barge_in": {
            "p50_ms": rnd(barge, 0.5),
            "p95_ms": rnd(barge, 0.95),
            "sample_count": len(barge),
        },
    }


def _log_breakdown(turn_no: int, t: dict[str, float]) -> None:
    if "speech_end" not in t or "tts_first_chunk" not in t:
        return
    lines: list[str] = []
    if "asr_finalized" in t:
        asr_ms = (t["asr_finalized"] - t["speech_end"]) * 1000
        lines.append(f"  ASR: {asr_ms:.0f}ms")
    if "llm_first_token" in t and "asr_finalized" in t:
        llm_ms = (t["llm_first_token"] - t["asr_finalized"]) * 1000
        lines.append(f"  LLM首token: {llm_ms:.0f}ms")
    if "llm_first_token" in t:
        tts_ms = (t["tts_first_chunk"] - t["llm_first_token"]) * 1000
        lines.append(f"  TTS首块: {tts_ms:.0f}ms")
    total_ms = (t["tts_first_chunk"] - t["speech_end"]) * 1000
    lines.append("  -------------------------")
    lines.append(f"  总延迟: {total_ms:.0f}ms")
    logger.info("[Turn %s] Latency breakdown:\n%s", turn_no, "\n".join(lines))
