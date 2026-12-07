"""VAD (Voice Activity Detection) utilities per TECH_PLAN §6.8.

Browser echo cancellation on speaker playback is unreliable. While assistant
audio is playing, the speech threshold is raised (noise floor × playback
multiplier) and barge-in must hold for playback_duration_ms. The noise floor
itself tracks a 3-second lower-quintile window so a broadcast or air
conditioner does not stick the threshold at the level measured at startup.
"""
import logging
import struct
from collections import deque
from typing import Literal

logger = logging.getLogger(__name__)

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

# Sliding noise floor: 3 s window, refreshed once a second, 20th percentile.
NOISE_WINDOW_FRAMES = 150
NOISE_UPDATE_FRAMES = 50
NOISE_FLOOR_MIN = 100.0
NOISE_FLOOR_MAX = 5000.0
DEFAULT_THRESHOLD_MULTIPLIER = 3.0
DEFAULT_PLAYBACK_THRESHOLD_MULTIPLIER = 8.0
PLAYBACK_BARGE_IN_MS = 300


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

    Bootstraps a noise floor from the first 500 ms, then keeps it current with
    a 3-second 20th-percentile window. Speech start is 60 ms above
    noise × normal multiplier. During assistant playback the multiplier rises
    and barge-in must hold for playback_duration_ms. Speech end remains 700 ms
    of silence. A 200 ms pre-roll buffer is kept for the start event.
    """

    def __init__(
        self,
        threshold_multiplier: float = DEFAULT_THRESHOLD_MULTIPLIER,
        playback_threshold_multiplier: float = DEFAULT_PLAYBACK_THRESHOLD_MULTIPLIER,
        playback_duration_ms: int = PLAYBACK_BARGE_IN_MS,
    ):
        self.normal_threshold_multiplier = threshold_multiplier
        self.playback_threshold_multiplier = playback_threshold_multiplier
        self.playback_duration_ms = playback_duration_ms
        self.reset()

    def reset(self):
        """Reset state machine for a new recording session."""
        self.state: Literal["calibrating", "idle", "speaking"] = "calibrating"
        self.noise_floor = 0.0
        self.threshold = 0.0

        # Calibration: collect RMS values for first 500 ms
        self.calibration_frames: list[float] = []

        # 3 s sliding window of ambient RMS. Speaker echo is not ambient.
        self.noise_window: deque[float] = deque(maxlen=NOISE_WINDOW_FRAMES)
        self.noise_floor_min = NOISE_FLOOR_MIN
        self.noise_floor_max = NOISE_FLOOR_MAX
        self.frame_count = 0
        self.threshold_multiplier = self.normal_threshold_multiplier

        # Pre-roll buffer: last 200 ms of audio (10 frames @ 20 ms each)
        self.pre_roll_frames: list[bytes] = []
        self.max_pre_roll_frames = PRE_ROLL_MS // FRAME_SIZE_MS  # 10

        # Speech detection counters (in frames)
        self.sustained_speech_frames = 0
        self.barge_in_speech_frames = 0  # Separate counter for barge-in during playback
        self.silence_frames = 0

        # Playback state (set externally)
        self.is_playing = False

    def update_noise_floor(self) -> None:
        """Recompute the noise floor from the 20th percentile of the window.

        Called once a second. The lower quintile ignores speech bursts. The
        result is clamped so silence cannot collapse the threshold to zero
        and a sustained roar cannot raise it past the point where speech
        can still be detected.
        """
        if len(self.noise_window) < NOISE_UPDATE_FRAMES:
            return

        sorted_rms = sorted(self.noise_window)
        percentile_20 = sorted_rms[int(len(sorted_rms) * 0.2)]
        updated = max(self.noise_floor_min, min(percentile_20, self.noise_floor_max))
        if updated != self.noise_floor:
            logger.info(
                "vad.noise_floor=%.1f threshold=%.1f playback=%s",
                updated,
                updated * self.threshold_multiplier,
                self.is_playing,
            )
        self.noise_floor = updated
        self.threshold = self.noise_floor * self.threshold_multiplier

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
            self.noise_window.append(rms)
            self.frame_count += 1
            self.pre_roll_frames.append(pcm16_frame)
            if len(self.pre_roll_frames) > self.max_pre_roll_frames:
                self.pre_roll_frames.pop(0)

            # After 500 ms, compute noise floor and threshold
            if len(self.calibration_frames) >= NOISE_FLOOR_DURATION_MS // FRAME_SIZE_MS:  # 25 frames
                mean = sum(self.calibration_frames) / len(self.calibration_frames)
                self.noise_floor = max(self.noise_floor_min, min(mean, self.noise_floor_max))
                self.threshold = self.noise_floor * self.threshold_multiplier
                self.state = "idle"

            return {"event": None}

        # Speaker echo is not room noise. Leave it out of the floor estimate.
        if not self.is_playing:
            self.noise_window.append(rms)
        self.frame_count += 1
        if self.frame_count % NOISE_UPDATE_FRAMES == 0:
            self.update_noise_floor()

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

                # Playback barge-in must clear the raised threshold for
                # playback_duration_ms (default 300 ms / 15 frames). Echo
                # that only clears the normal threshold never counts.
                if self.is_playing:
                    barge_frames = max(1, self.playback_duration_ms // FRAME_SIZE_MS)
                    self.barge_in_speech_frames += 1
                    if self.barge_in_speech_frames == barge_frames:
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
        """Raise or restore the speech threshold around assistant playback."""
        self.is_playing = is_playing
        self.threshold_multiplier = (
            self.playback_threshold_multiplier
            if is_playing
            else self.normal_threshold_multiplier
        )
        if self.noise_floor > 0:
            self.threshold = self.noise_floor * self.threshold_multiplier
        if not is_playing:
            self.barge_in_speech_frames = 0


def prepend_pre_roll(audio_buffer: bytes, pre_roll: bytes) -> bytes:
    """Prepend pre-roll audio to the turn's audio buffer.

    Args:
        audio_buffer: Existing audio buffer for this turn
        pre_roll: Pre-roll audio (200 ms) from VAD

    Returns:
        Combined audio buffer (pre-roll + existing)
    """
    return pre_roll + audio_buffer
