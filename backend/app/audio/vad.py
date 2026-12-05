"""VAD (Voice Activity Detection) utilities per TECH_PLAN §6.8.

Browser echo cancellation on Web Audio playback is unreliable, so VAD barge-in
is a headphones-only feature (spike result: docs/spike_results.md).
"""
import struct
from typing import Literal

# VAD thresholds from §6.8
NOISE_FLOOR_DURATION_MS = 500
SPEECH_START_MS = 60
BARGE_IN_MS = 200
SPEECH_END_MS = 700
PRE_ROLL_MS = 200

# Audio format: PCM16 mono @ 16 kHz (20 ms frames = 320 samples = 640 bytes)
SAMPLE_RATE = 16000
FRAME_SIZE_MS = 20
FRAME_SIZE_SAMPLES = SAMPLE_RATE * FRAME_SIZE_MS // 1000  # 320
FRAME_SIZE_BYTES = FRAME_SIZE_SAMPLES * 2  # 640 (16-bit = 2 bytes)


def compute_rms(pcm16_frame: bytes) -> float:
    """Compute RMS energy of a PCM16 mono frame.

    Args:
        pcm16_frame: PCM16 mono audio frame (640 bytes for 20 ms @ 16 kHz)

    Returns:
        RMS energy value
    """
    if len(pcm16_frame) < 2:
        return 0.0

    # Unpack 16-bit signed samples
    num_samples = len(pcm16_frame) // 2
    samples = struct.unpack(f"<{num_samples}h", pcm16_frame[:num_samples * 2])

    # Compute RMS
    sum_squares = sum(s * s for s in samples)
    rms = (sum_squares / num_samples) ** 0.5
    return rms


class VadState:
    """VAD state machine per TECH_PLAN §6.8.

    Tracks noise floor from first 500 ms, then detects speech start (60 ms),
    barge-in (200 ms sustained during playback), and speech end (700 ms silence).
    Maintains a 200 ms pre-roll buffer.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        """Reset state machine for a new recording session."""
        self.state: Literal["calibrating", "idle", "speaking"] = "calibrating"
        self.noise_floor = 0.0
        self.threshold = 0.0

        # Calibration: collect RMS values for first 500 ms
        self.calibration_frames: list[float] = []

        # Pre-roll buffer: last 200 ms of audio (10 frames @ 20 ms each)
        self.pre_roll_frames: list[bytes] = []
        self.max_pre_roll_frames = PRE_ROLL_MS // FRAME_SIZE_MS  # 10

        # Speech detection counters (in frames)
        self.sustained_speech_frames = 0
        self.barge_in_speech_frames = 0  # Separate counter for barge-in during playback
        self.silence_frames = 0

        # Playback state (set externally)
        self.is_playing = False

    def process_frame(self, pcm16_frame: bytes) -> dict:
        """Process one audio frame and return detected events.

        Args:
            pcm16_frame: PCM16 mono audio frame (640 bytes for 20 ms @ 16 kHz)

        Returns:
            Dict with keys:
            - event: "speech_start" | "barge_in" | "speech_end" | None
            - pre_roll: bytes (concatenated pre-roll frames) if event == "speech_start"
        """
        rms = compute_rms(pcm16_frame)

        # Calibration phase: collect noise floor from first 500 ms
        if self.state == "calibrating":
            self.calibration_frames.append(rms)
            self.pre_roll_frames.append(pcm16_frame)
            if len(self.pre_roll_frames) > self.max_pre_roll_frames:
                self.pre_roll_frames.pop(0)

            # After 500 ms, compute noise floor and threshold
            if len(self.calibration_frames) >= NOISE_FLOOR_DURATION_MS // FRAME_SIZE_MS:  # 25 frames
                self.noise_floor = sum(self.calibration_frames) / len(self.calibration_frames)
                self.threshold = self.noise_floor * 3
                self.state = "idle"

            return {"event": None}

        # Update pre-roll buffer
        self.pre_roll_frames.append(pcm16_frame)
        if len(self.pre_roll_frames) > self.max_pre_roll_frames:
            self.pre_roll_frames.pop(0)

        is_speech = rms > self.threshold

        # State transitions
        if self.state == "idle":
            if is_speech:
                self.sustained_speech_frames += 1
                # Speech start: 60 ms sustained (3 frames @ 20 ms)
                if self.sustained_speech_frames >= SPEECH_START_MS // FRAME_SIZE_MS:
                    self.state = "speaking"
                    # Emit speech_start with pre-roll buffer
                    pre_roll = b"".join(self.pre_roll_frames)
                    return {"event": "speech_start", "pre_roll": pre_roll}
            else:
                self.sustained_speech_frames = 0

        elif self.state == "speaking":
            if is_speech:
                self.sustained_speech_frames += 1
                self.silence_frames = 0

                # Barge-in: 200 ms sustained speech during playback (10 frames)
                if self.is_playing:
                    self.barge_in_speech_frames += 1
                    if self.barge_in_speech_frames >= BARGE_IN_MS // FRAME_SIZE_MS:
                        # Only emit barge-in once
                        if self.barge_in_speech_frames == BARGE_IN_MS // FRAME_SIZE_MS:
                            return {"event": "barge_in"}
                else:
                    self.barge_in_speech_frames = 0
            else:
                self.barge_in_speech_frames = 0
                self.silence_frames += 1
                # Speech end: 700 ms silence (35 frames @ 20 ms)
                if self.silence_frames >= SPEECH_END_MS // FRAME_SIZE_MS:
                    self.state = "idle"
                    self.sustained_speech_frames = 0
                    self.silence_frames = 0
                    return {"event": "speech_end"}

        return {"event": None}

    def set_playback_state(self, is_playing: bool):
        """Update playback state for barge-in detection."""
        self.is_playing = is_playing


def prepend_pre_roll(audio_buffer: bytes, pre_roll: bytes) -> bytes:
    """Prepend pre-roll audio to the turn's audio buffer.

    Args:
        audio_buffer: Existing audio buffer for this turn
        pre_roll: Pre-roll audio (200 ms) from VAD

    Returns:
        Combined audio buffer (pre-roll + existing)
    """
    return pre_roll + audio_buffer
