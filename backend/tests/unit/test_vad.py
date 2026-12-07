"""Unit tests for VAD state machine logic."""
import pytest

from app.audio.vad import (
    FRAME_SIZE_MS,
    NOISE_FLOOR_DURATION_MS,
    SPEECH_END_MS,
    SPEECH_START_MS,
    VadState,
    compute_rms,
)


def test_compute_rms():
    """Test RMS computation."""
    # Silence: all zeros
    silence = b"\x00" * 640
    assert compute_rms(silence) == 0.0

    # Simple signal: alternating +1000, -1000
    samples = [1000, -1000] * 160  # 320 samples
    pcm = b"".join(s.to_bytes(2, "little", signed=True) for s in samples)
    rms = compute_rms(pcm)
    assert 900 < rms < 1100  # Should be around 1000


def test_vad_calibration():
    """Test VAD calibration phase (first 500 ms)."""
    vad = VadState()

    # First 25 frames (500 ms @ 20 ms/frame): calibration
    noise_frames = 25
    for _ in range(noise_frames - 1):
        result = vad.process_frame(_make_frame(100))
        assert result["event"] is None
        assert vad.state == "calibrating"

    # Last calibration frame: transitions to idle
    result = vad.process_frame(_make_frame(100))
    assert result["event"] is None
    assert vad.state == "idle"
    assert vad.noise_floor > 0
    assert vad.threshold == vad.noise_floor * 3


def test_vad_speech_start():
    """Test speech start detection (60 ms sustained)."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # Threshold = 300. Send 2 frames @ 400 (not enough)
    for _ in range(2):
        result = vad.process_frame(_make_frame(400))
        assert result["event"] is None

    # 3rd frame @ 400: triggers speech_start (sustained_speech_frames = 3)
    result = vad.process_frame(_make_frame(400))
    assert result["event"] == "speech_start"
    assert "pre_roll" in result
    assert len(result["pre_roll"]) > 0  # Pre-roll buffer
    assert vad.state == "speaking"


def test_vad_speech_end():
    """Test speech end detection (700 ms silence)."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # Start speech
    for _ in range(3):
        vad.process_frame(_make_frame(400))

    # Send 34 frames of silence (680 ms, not enough)
    for _ in range(34):
        result = vad.process_frame(_make_frame(50))
        assert result["event"] is None
        assert vad.state == "speaking"

    # 35th frame: triggers speech_end
    result = vad.process_frame(_make_frame(50))
    assert result["event"] == "speech_end"
    assert vad.state == "idle"


def test_vad_barge_in_during_playback():
    """Playback barge-in needs energy above 8× noise for 300 ms."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # Start speech (3 frames to trigger speech_start)
    for _ in range(2):
        vad.process_frame(_make_frame(400))
    result = vad.process_frame(_make_frame(400))
    assert result["event"] == "speech_start"

    vad.set_playback_state(True)
    assert vad.threshold == pytest.approx(vad.noise_floor * 8)

    loud = int(vad.threshold) + 100
    playback_frames = 300 // FRAME_SIZE_MS  # 15
    for _ in range(playback_frames - 1):
        result = vad.process_frame(_make_frame(loud))
        assert result["event"] is None

    result = vad.process_frame(_make_frame(loud))
    assert result["event"] == "barge_in"

    result = vad.process_frame(_make_frame(loud))
    assert result["event"] is None


def test_playback_echo_does_not_barge_in():
    """Energy between 3× and 8× noise is speech when idle, echo while playing."""
    vad = VadState()
    _calibrate(vad, noise_level=100)
    for _ in range(3):
        vad.process_frame(_make_frame(400))
    assert vad.state == "speaking"

    vad.set_playback_state(True)
    for _ in range(20):
        result = vad.process_frame(_make_frame(400))
        assert result["event"] is None
    assert vad.barge_in_speech_frames == 0


def test_playback_threshold_restores_after_stop():
    vad = VadState()
    _calibrate(vad, noise_level=100)
    normal = vad.threshold
    vad.set_playback_state(True)
    assert vad.threshold == pytest.approx(normal * 8 / 3)
    vad.set_playback_state(False)
    assert vad.threshold == pytest.approx(normal)
    assert vad.is_playing is False


def test_noise_floor_adapts_and_clamps():
    """20th percentile tracks a new ambient and stays inside the clamp."""
    vad = VadState()
    _calibrate(vad, noise_level=200)

    for _ in range(200):
        vad.process_frame(_make_frame(1000))
    assert vad.noise_floor == pytest.approx(1000)
    assert vad.threshold == pytest.approx(3000)

    for _ in range(200):
        vad.process_frame(_make_frame(1))
    assert vad.noise_floor == vad.noise_floor_min

    for _ in range(200):
        vad.process_frame(_make_frame(20000))
    assert vad.noise_floor == vad.noise_floor_max


def test_playback_echo_is_excluded_from_noise_floor():
    vad = VadState()
    _calibrate(vad, noise_level=200)
    floor = vad.noise_floor
    vad.set_playback_state(True)
    for _ in range(200):
        vad.process_frame(_make_frame(4000))
    assert vad.noise_floor == pytest.approx(floor)


def test_vad_no_barge_in_without_playback():
    """Test that barge-in is not triggered when not playing."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # Start speech (trigger speech_start)
    for _ in range(2):
        vad.process_frame(_make_frame(400))
    result = vad.process_frame(_make_frame(400))
    assert result["event"] == "speech_start"

    # Playback is off (default)
    assert vad.is_playing is False

    # Send 20 frames @ 400 (400 ms sustained speech without playback)
    for _ in range(20):
        result = vad.process_frame(_make_frame(400))
        assert result["event"] is None  # No barge-in without playback


def test_vad_pre_roll_buffer():
    """Test that pre-roll buffer contains 200 ms (10 frames)."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # Send 2 frames (not enough to trigger)
    for _ in range(2):
        vad.process_frame(_make_frame(400))

    # 3rd frame triggers speech_start
    result = vad.process_frame(_make_frame(400))
    assert result["event"] == "speech_start"

    # Pre-roll should be ~10 frames @ 640 bytes each = 6400 bytes
    # (actual size depends on when speech started, but should be in that range)
    pre_roll = result["pre_roll"]
    assert 5000 < len(pre_roll) < 7000


def test_vad_reset():
    """Test VAD reset."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # Start speech
    for _ in range(5):
        vad.process_frame(_make_frame(400))

    assert vad.state == "speaking"

    # Reset
    vad.reset()
    assert vad.state == "calibrating"
    assert vad.noise_floor == 0
    assert vad.threshold == 0
    assert len(vad.pre_roll_frames) == 0


def test_vad_alternating_speech_silence():
    """Test multiple speech segments."""
    vad = VadState()
    _calibrate(vad, noise_level=100)

    # First speech segment (3 frames to trigger speech_start)
    for _ in range(2):
        vad.process_frame(_make_frame(400))
    result = vad.process_frame(_make_frame(400))
    assert result["event"] == "speech_start"

    # Silence: triggers speech_end after 35 frames (700 ms)
    for _ in range(34):
        vad.process_frame(_make_frame(50))
    result = vad.process_frame(_make_frame(50))
    assert result["event"] == "speech_end"

    # Second speech segment
    for _ in range(2):
        vad.process_frame(_make_frame(400))
    result = vad.process_frame(_make_frame(400))
    assert result["event"] == "speech_start"


# Helpers


def _make_frame(rms_level: float) -> bytes:
    """Generate a PCM16 frame with the given RMS level.

    Args:
        rms_level: Target RMS energy

    Returns:
        640-byte PCM16 frame (320 samples @ 16 kHz, 20 ms)
    """
    # Simple: all samples are the same value
    sample_value = int(rms_level)
    samples = [sample_value] * 320
    return b"".join(s.to_bytes(2, "little", signed=True) for s in samples)


def _calibrate(vad: VadState, noise_level: float) -> None:
    """Run VAD through calibration phase.

    Args:
        vad: VadState instance
        noise_level: RMS level for calibration frames
    """
    frames = NOISE_FLOOR_DURATION_MS // FRAME_SIZE_MS  # 25
    for _ in range(frames):
        vad.process_frame(_make_frame(noise_level))
    assert vad.state == "idle"
