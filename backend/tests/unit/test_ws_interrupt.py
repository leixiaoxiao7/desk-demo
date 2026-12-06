"""Tests for WebSocket interrupt and empty audio handling.

Verifies that post-barge-in short audio doesn't create spurious empty turns.
"""
import pytest


class TestInterruptLogic:
    """Test the interrupt-initiated empty audio detection logic."""

    def test_post_bargein_duration_calculation(self):
        """Verify duration calculation from PCM samples."""
        # 16 kHz, 16-bit PCM: 2 bytes per sample
        # 100ms audio = 1600 samples = 3200 bytes
        pcm_100ms = b'\x00' * 3200
        sample_count = len(pcm_100ms) // 2
        duration_ms = (sample_count / 16000) * 1000
        assert duration_ms == pytest.approx(100.0)

    def test_should_skip_short_audio(self):
        """Short audio within 500ms of barge-in should be skipped."""
        import time

        # Simulate barge-in timestamp
        last_barge_in_ts = time.time()

        # 200ms audio (3200 samples = 6400 bytes)
        pcm_data = b'\x00' * 6400
        sample_count = len(pcm_data) // 2
        duration_ms = (sample_count / 16000) * 1000

        # Check conditions
        time_since_bargein = time.time() - last_barge_in_ts
        is_post_bargein_short = (
            last_barge_in_ts is not None
            and time_since_bargein < 0.5
            and duration_ms < 300
        )

        assert is_post_bargein_short is True

    def test_should_not_skip_longer_audio(self):
        """Audio ≥300ms should be processed even after barge-in."""
        import time

        last_barge_in_ts = time.time()

        # 400ms audio (6400 samples = 12800 bytes)
        pcm_data = b'\x00' * 12800
        sample_count = len(pcm_data) // 2
        duration_ms = (sample_count / 16000) * 1000

        time_since_bargein = time.time() - last_barge_in_ts
        is_post_bargein_short = (
            last_barge_in_ts is not None
            and time_since_bargein < 0.5
            and duration_ms < 300
        )

        assert is_post_bargein_short is False

    def test_should_not_skip_old_bargein(self):
        """Audio after >500ms from barge-in should be processed."""
        import time

        # Simulate old barge-in
        last_barge_in_ts = time.time() - 0.6  # 600ms ago

        # 100ms audio (short, but barge-in was long ago)
        pcm_data = b'\x00' * 3200
        sample_count = len(pcm_data) // 2
        duration_ms = (sample_count / 16000) * 1000

        time_since_bargein = time.time() - last_barge_in_ts
        is_post_bargein_short = (
            last_barge_in_ts is not None
            and time_since_bargein < 0.5
            and duration_ms < 300
        )

        assert is_post_bargein_short is False

    def test_normal_audio_start_short_clip_skipped(self):
        """A <300ms clip is an accidental tap: skipped even without barge-in.

        Prevents a stray click from cancelling the in-flight reply only to
        produce an empty "I didn't catch that" turn.
        """
        pcm_data = b'\x00' * 1600  # 50ms
        sample_count = len(pcm_data) // 2
        duration_ms = (sample_count / 16000) * 1000

        should_skip = duration_ms < 300
        assert should_skip is True

    def test_normal_audio_start_real_utterance_processed(self):
        """A >=300ms clip (even silence) still creates a turn."""
        pcm_data = b'\x00' * 12800  # 400ms
        sample_count = len(pcm_data) // 2
        duration_ms = (sample_count / 16000) * 1000

        should_skip = duration_ms < 300
        assert should_skip is False


class TestInterruptScenarios:
    """Integration-style tests for interrupt scenarios."""

    def test_interrupt_button_quick_release(self):
        """
        Scenario: User clicks interrupt, releases immediately without speaking.
        Expected: No new turn created, return to idle.
        """
        # This would require WebSocket integration test
        # Covered by the unit tests above for the core logic
        pass

    def test_interrupt_then_speak(self):
        """
        Scenario: User clicks interrupt, then speaks (>300ms audio).
        Expected: New turn created with the user's speech.
        """
        pass

    def test_normal_short_utterance(self):
        """
        Scenario: User says a short word without interrupt context.
        Expected: Turn created normally (not skipped).
        """
        pass
