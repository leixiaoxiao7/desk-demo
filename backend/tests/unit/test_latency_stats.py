"""Latency sample buffer and percentile stats."""
import pytest

from app.runtime.latency import (
    latency_stats,
    note_barge_in,
    record_completed_turn,
    reset_latency_samples,
)


@pytest.fixture(autouse=True)
def _clear_samples():
    reset_latency_samples()
    yield
    reset_latency_samples()


def test_voice_turn_percentiles():
    base = 1_000.0
    # totals 800 / 1100 / 1500 ms. percentile index is int(n * p):
    # p50 → 1 (1100), p95 → 2 (1500).
    record_completed_turn(1, {
        "speech_end": base,
        "asr_finalized": base + 0.20,
        "llm_first_token": base + 0.50,
        "tts_first_chunk": base + 0.80,
    })
    record_completed_turn(2, {
        "speech_end": base,
        "asr_finalized": base + 0.30,
        "llm_first_token": base + 0.70,
        "tts_first_chunk": base + 1.10,
    })
    record_completed_turn(3, {
        "speech_end": base,
        "asr_finalized": base + 0.40,
        "llm_first_token": base + 1.00,
        "tts_first_chunk": base + 1.50,
    })
    # Text turns have no speech_end and must not enter the voice sample.
    record_completed_turn(4, {"llm_first_token": base})

    stats = latency_stats()
    assert stats["total"]["sample_count"] == 3
    assert stats["total"]["p50_ms"] == 1100.0
    assert stats["total"]["p95_ms"] == 1500.0
    assert stats["breakdown"]["asr_p50"] == 300.0
    assert stats["breakdown"]["llm_p50"] == 400.0
    assert stats["breakdown"]["tts_p50"] == 400.0


def test_barge_in_samples_are_separate_from_turns():
    note_barge_in(12.0)
    note_barge_in(40.0)
    note_barge_in(280.0)
    stats = latency_stats()
    assert stats["barge_in"]["sample_count"] == 3
    assert stats["barge_in"]["p95_ms"] == 280.0
    assert stats["total"]["sample_count"] == 0


def test_empty_stats_are_zero():
    stats = latency_stats()
    assert stats["total"]["p50_ms"] == 0.0
    assert stats["total"]["p95_ms"] == 0.0
    assert stats["barge_in"]["sample_count"] == 0


@pytest.mark.asyncio
async def test_latency_stats_route():
    from app.api.staff import get_latency_stats

    note_barge_in(25.0)
    body = await get_latency_stats()
    assert body["barge_in"]["sample_count"] == 1
    assert body["barge_in"]["p50_ms"] == 25.0
