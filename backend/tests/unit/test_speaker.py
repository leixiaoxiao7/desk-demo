"""Speaker-profile cosine checks for P3 (log-only, no real Azure calls)."""
import wave
import io

import numpy as np
import pytest

from app.audio.speaker import (
    SPEAKER_CHECK_BYTES,
    SPEAKER_MIN_BYTES,
    SpeakerProfile,
    blocks_turn,
    build_mismatch_payload,
    consume_speaker_audio,
)
from app.providers.azure_speaker import (
    _call_azure_api,
    _pcm16_to_wav,
    extract_embedding,
)


def _unit_pair(seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    base = rng.normal(size=512)
    base /= np.linalg.norm(base)
    noise = rng.normal(size=512)
    noise -= base * np.dot(base, noise)
    noise /= np.linalg.norm(noise)
    return base, noise


def _blend(base: np.ndarray, noise: np.ndarray, alpha: float) -> np.ndarray:
    vector = (1.0 - alpha) * base + alpha * noise
    return vector / np.linalg.norm(vector)


def test_same_speaker_similarity_band():
    """TC-P3-01: same speaker stays in 0.75–0.95 and above the 0.65 gate."""
    profile = SpeakerProfile()
    base, noise = _unit_pair(1)
    profile.set_reference(base)
    scores = [
        profile.check_similarity(_blend(base, noise, alpha))
        for alpha in np.linspace(0.25, 0.45, 20)
    ]
    assert len(scores) == 20
    assert min(scores) >= 0.75
    assert max(scores) <= 0.95
    assert all(build_mismatch_payload(s, 1, 0.65, "log_only") is None for s in scores)


def test_different_speaker_similarity_band():
    """TC-P3-02: a different speaker stays in 0.3–0.6 and is only logged."""
    profile = SpeakerProfile()
    base, noise = _unit_pair(2)
    profile.set_reference(base)
    scores = [
        profile.check_similarity(_blend(base, noise, alpha))
        for alpha in np.linspace(0.58, 0.75, 20)
    ]
    assert len(scores) == 20
    assert min(scores) >= 0.3
    assert max(scores) <= 0.6
    payloads = [build_mismatch_payload(s, 7, 0.65, "log_only") for s in scores]
    assert all(p is not None and p["action"] == "log_only" for p in payloads)
    assert all(not blocks_turn(p["action"]) for p in payloads)


def test_threshold_does_not_block_the_turn():
    """TC-P3-03: 0.65 records a mismatch and never stops the dialogue."""
    for action in ("log_only", "warn_user", "block"):
        payload = build_mismatch_payload(0.52, 7, 0.65, action)
        assert payload == {"turn_no": 7, "similarity": 0.52, "action": action}
        assert blocks_turn(action) is False
    assert build_mismatch_payload(0.65, 1, 0.65, "log_only") is None
    assert build_mismatch_payload(0.9, 1, 0.65, "warn_user") is None


def test_unknown_action_falls_back_to_log_only():
    payload = build_mismatch_payload(0.2, None, 0.65, "drop")
    assert payload is not None
    assert payload["action"] == "log_only"
    assert payload["turn_no"] is None


def test_first_check_has_no_reference_and_reset_clears_history():
    profile = SpeakerProfile()
    vector = np.ones(512)
    assert profile.check_similarity(vector) == 1.0
    assert profile.get_stats()["count"] == 0

    profile.set_reference(vector)
    score = profile.check_similarity(vector)
    assert score == pytest.approx(1.0)
    stats = profile.get_stats()
    assert stats["count"] == 1
    assert stats["mean"] == pytest.approx(1.0)

    profile.reset()
    assert profile.reference_embedding is None
    assert profile.get_stats() == {"mean": 1.0, "min": 1.0, "max": 1.0, "count": 0}


def test_zero_norm_returns_zero():
    profile = SpeakerProfile()
    profile.set_reference(np.zeros(512))
    assert profile.check_similarity(np.ones(512)) == 0.0
    assert profile.similarity_history == []


def test_consume_speaker_audio_thresholds():
    buffer = bytearray()
    assert consume_speaker_audio(buffer, b"\x00" * (SPEAKER_CHECK_BYTES - 1), flush=False) is None
    chunk = consume_speaker_audio(buffer, b"\x00\x01", flush=False)
    assert chunk is not None
    assert len(chunk) >= SPEAKER_CHECK_BYTES
    assert buffer == bytearray()

    short = bytearray(b"\x00" * (SPEAKER_MIN_BYTES - 1))
    assert consume_speaker_audio(short, None, flush=True) is None
    assert short == bytearray()

    enough = bytearray(b"\x00" * SPEAKER_MIN_BYTES)
    flushed = consume_speaker_audio(enough, None, flush=True)
    assert flushed is not None
    assert len(flushed) == SPEAKER_MIN_BYTES


def test_pcm16_wraps_as_wav():
    pcm = b"\x00\x01" * 100
    data = _pcm16_to_wav(pcm, 16000)
    assert data[:4] == b"RIFF"
    with wave.open(io.BytesIO(data), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 16000
        assert wav.readframes(wav.getnframes()) == pcm


async def test_mock_embedding_is_stable_unit_vector():
    first = await extract_embedding(b"\x00\x00" * 1600)
    second = await extract_embedding(b"\x01\x00" * 3200)
    assert first.shape == (512,)
    assert np.linalg.norm(first) == pytest.approx(1.0)
    assert np.allclose(first, second)


async def test_azure_speaker_api_is_not_called():
    with pytest.raises(NotImplementedError):
        await _call_azure_api(b"RIFF")
