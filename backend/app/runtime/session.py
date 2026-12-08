"""Session state and runtime for a single WebSocket connection.

Manages:
- Current turn execution
- Background tasks
- Session state (lang_mode, patient_id, etc.)
- Outbox for sending messages
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import secrets
import time
import uuid
import wave
from dataclasses import dataclass, field
from typing import Any

from app.audio.speaker import SpeakerProfile
from app.protocol.events import Lang, LangMode, VoiceMode
from app.runtime.history import History
from app.runtime.outbox import Outbox
from app.runtime.turn import (
    AsrOutcome,
    AudioInput,
    TextInput,
    TurnPipeline,
    is_blank_transcript,
    live_pending_view,
)

logger = logging.getLogger(__name__)

# How long a preempting clip waits for the in-flight turn's transcript, so
# the preempted words are carried into the next turn instead of lost.
PREEMPT_TRANSCRIPT_WAIT_S = 2.0


def pcm_to_wav(pcm: bytes) -> bytes:
    """Wrap 16 kHz mono 16-bit PCM in a WAV container."""
    wav_io = io.BytesIO()
    with wave.open(wav_io, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(pcm)
    return wav_io.getvalue()


def _log_task_exception(task: asyncio.Task) -> None:
    """Log exceptions from background tasks."""
    try:
        exc = task.exception()
        if exc and not isinstance(exc, asyncio.CancelledError):
            logger.error(f"Background task failed: {exc}", exc_info=exc)
    except asyncio.CancelledError:
        pass


@dataclass
class SessionState:
    """State for a session that persists across turns."""

    session_id: str
    # Human-readable call reference (会话编号, e.g. C042517), assigned at
    # creation and kept stable across resumes; shown on all three views.
    ref: str | None = None
    lang_mode: LangMode = "auto"
    patient_id: str | None = None
    patient: Any = None  # PatientContext cached
    last_user_lang: Lang | None = None
    # Language the caller explicitly asked the desk to use ("讲普通话").
    # Sticky for the rest of the session until another explicit switch
    # request; per-turn detection must not silently revert it.
    requested_lang: Lang | None = None
    last_skill: str | None = None
    # Last service-flow skill (booking/manage_appointment/profile) and the
    # turn it was routed; the router's final fallback continues an in-flight
    # flow instead of dropping mid-booking utterances into clinic_faq.
    last_service_skill: str | None = None
    last_service_turn: int = 0
    pending: Any = None  # ActionView if any
    offered_slots: set[tuple[str, str]] = field(default_factory=set)  # (doctor_id, start)
    human_takeover: bool = False  # True when human receptionist has taken over
    # Participant-chosen voice interaction mode; monitors read it via the
    # state event / live-sessions summary, only the participant may set it.
    voice_mode: VoiceMode = "traditional"
    # Consecutive blank-ASR turns. The first gets the "didn't catch that"
    # reprompt; later ones stay silent so continuous mode cannot loop the
    # reprompt on noise/echo. Reset by any non-blank transcript.
    consecutive_empty: int = 0
    ended: bool = False
    # Timestamps from audio_start/audio_end before the turn pipeline runs.
    ingress_timings: dict[str, float] = field(default_factory=dict)


class SessionRuntime:
    """Runtime for a single session.

    Manages the lifecycle of:
    - WebSocket message sending (via Outbox)
    - Current turn execution
    - Background tasks
    """

    def __init__(self, state: SessionState, outbox: Outbox, deps=None, history=None):
        """Initialize session runtime.

        Args:
            state: Session state.
            outbox: Outbox for sending messages.
            deps: Dependencies (optional, will call get_deps if not provided).
            history: History (optional, creates new if not provided).
        """
        self.state = state
        self.outbox = outbox
        self.started_at_ms = int(time.time() * 1000)
        self._current_turn: asyncio.Task | None = None
        self._background: set[asyncio.Task] = set()
        self._closing = False
        # Streamline follow-up check: a clip that arrived while a turn was
        # in flight, transcribed before it may cancel that turn.
        self._precheck_task: asyncio.Task | None = None
        self._precheck_pcm = b""
        self._precheck_open = False

        # Get deps
        if deps is None:
            from app.deps import get_deps
            deps = get_deps()

        self._deps = deps

        # Create history
        if history is None:
            history = History()

        # Create turn pipeline with emit function, outbox, and spawn_background
        self.pipeline = TurnPipeline(self.state, self._emit, deps, history, outbox, self.spawn_background)
        self.speaker_profile = SpeakerProfile()
        self.speaker_audio = bytearray()

    async def _emit(
        self, event_type: str, payload: dict, turn_no: int | None = None
    ) -> None:
        """Emit an event through the outbox.

        Args:
            event_type: Event type name.
            payload: Event payload.
            turn_no: Explicit turn number (defaults to pipeline.turn_no).
        """
        import time
        import uuid

        if turn_no is None and hasattr(self, "pipeline"):
            turn_no = self.pipeline.turn_no

        envelope = {
            "type": event_type,
            "id": str(uuid.uuid4()),
            "ts": int(time.time() * 1000),
            "turn_no": turn_no,
            "payload": payload,
        }
        await self.outbox.send_json(envelope)

    async def start_turn(self, inp: TextInput | AudioInput) -> None:
        """Start a new turn.

        Cancels any current turn first, then starts the new one.

        Args:
            inp: User input.
        """
        # Cancel current turn if any
        await self.cancel_current_turn()

        # Start new turn
        self._current_turn = asyncio.create_task(self._run_turn(inp))

    def pending_view(self) -> dict | None:
        """Live confirmation card for state events and the live-session list."""
        return live_pending_view(
            getattr(self._deps, "action_service", None), self.state.session_id
        )

    def active_turn_no(self) -> int | None:
        """Turn number of the in-flight task, if any."""
        if self._current_turn is None or self._current_turn.done():
            return None
        return self.pipeline.turn_no

    async def preempt_current_turn(self) -> int | None:
        """Cancel the in-flight turn because the caller started speaking.

        Unlike a plain cancel, an unanswered preempted turn hands its text to
        the next turn. Returns the cancelled turn number, if any.
        """
        turn_no = self.active_turn_no()
        self.pipeline.carry_on_cancel = True
        try:
            await self.cancel_current_turn()
        finally:
            self.pipeline.carry_on_cancel = False
        return turn_no

    async def submit_audio(self, pcm: bytes, *, after_barge_in: bool = False) -> None:
        """Turn a finished clip into a turn.

        Streamline with a turn in flight: the VAD also fires on noise, breath
        and echo, so the clip must come back as real speech (non-blank, past
        the confidence gate) before it may cancel that turn. Blank clips are
        dropped and the turn keeps going. Otherwise the turn starts now.
        """
        if (
            self._precheck_task is not None
            and not self._precheck_task.done()
            and self._precheck_open
        ):
            # The caller kept talking while the last clip was being checked:
            # both clips are one utterance.
            await self._cancel_precheck()
            pcm = self._precheck_pcm + pcm
        elif self.state.voice_mode != "streamline" or self.active_turn_no() is None:
            await self.start_turn(
                AudioInput(wav=pcm_to_wav(pcm), after_barge_in=after_barge_in)
            )
            return

        self._precheck_pcm = pcm
        self._precheck_open = True
        self._precheck_task = asyncio.create_task(self._precheck(pcm, after_barge_in))
        self._precheck_task.add_done_callback(_log_task_exception)

    async def _precheck(self, pcm: bytes, after_barge_in: bool) -> None:
        wav = pcm_to_wav(pcm)
        outcome: AsrOutcome | None
        try:
            outcome = await self.pipeline.transcribe(wav)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Let the turn's own ASR step retry and surface the error.
            logger.warning("Follow-up ASR check failed (%s); treating clip as speech", exc)
            outcome = None
        self._precheck_open = False

        if outcome is not None and is_blank_transcript(outcome.text):
            active = self.pipeline.active_turn
            if active is not None:
                active.trace.flags.append("followup_empty_ignored")
            logger.info("Streamline follow-up clip was blank; in-flight turn continues")
            return

        active = self.pipeline.active_turn
        if active is not None and not active.transcribed.is_set():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(
                    active.transcribed.wait(), timeout=PREEMPT_TRANSCRIPT_WAIT_S
                )

        cancelled_turn = await self.preempt_current_turn()
        if cancelled_turn is not None:
            # Stop any reply audio the old turn already queued on the client.
            for event_type in ("clear_audio", "turn_cancelled"):
                await self.outbox.send_json({
                    "type": event_type,
                    "id": str(uuid.uuid4()),
                    "ts": int(time.time() * 1000),
                    "turn_no": cancelled_turn,
                    "payload": {} if event_type == "clear_audio" else {"turn_no": cancelled_turn},
                })
        await self.start_turn(
            AudioInput(wav=wav, asr=outcome, after_barge_in=after_barge_in)
        )

    async def _cancel_precheck(self) -> None:
        task, self._precheck_task = self._precheck_task, None
        self._precheck_open = False
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _run_turn(self, inp: TextInput | AudioInput) -> None:
        try:
            await self.pipeline.run(inp)
        finally:
            if self._current_turn is asyncio.current_task():
                self._current_turn = None

    async def cancel_current_turn(self) -> None:
        """Cancel the current turn and await its completion.

        MUST await the cancelled task before returning (per §12.1).
        """
        if self._current_turn is None:
            return

        if not self._current_turn.done():
            logger.debug(
                f"Cancelling current turn for session {self.state.session_id}"
            )
            self._current_turn.cancel()
            try:
                await self._current_turn
            except asyncio.CancelledError:
                pass
            except BaseExceptionGroup as eg:
                # TaskGroup wraps the turn's CancelledError in a group.
                others = [e for e in eg.exceptions if not isinstance(e, asyncio.CancelledError)]
                if others:
                    logger.error(f"Error awaiting cancelled turn: {others}")
            except Exception as e:
                logger.error(f"Error awaiting cancelled turn: {e}")

        self._current_turn = None

    def spawn_background(self, coro) -> None:
        """Spawn a background task.

        Background tasks are allowed to complete on session detach,
        but are cancelled on close if they don't finish within 2s.

        Args:
            coro: Coroutine to run in background.
        """
        if self._closing:
            # Already closing, don't accept new tasks
            coro.close()
            return

        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        task.add_done_callback(_log_task_exception)

    def set_human_takeover(self, enabled: bool) -> None:
        """Mark that a human receptionist has taken over (or released) the conversation.

        When enabled=True, subsequent assistant messages will be marked as sender_type="human".
        """
        self.state.human_takeover = enabled
        logger.info(f"Session {self.state.session_id}: human_takeover={enabled}")

    async def send_human_message(self, text: str) -> None:
        """Send a human receptionist message directly (bypass AI, just TTS).

        This is called when human_takeover=True and receptionist sends text_input.
        It emits the message as assistant_sentence with sender_type="human" and synthesizes audio.

        Args:
            text: Human receptionist's message text
        """
        # Cancel any active AI turn first
        await self.cancel_current_turn()

        # Use the pipeline's direct speech method (we'll add this next)
        await self.pipeline.send_human_reply(text)

    async def end(self, ended_by: str) -> bool:
        """End the session for every attached client; False if already ended."""
        if self.state.ended:
            return False
        self.state.ended = True
        await self._cancel_precheck()
        await self.cancel_current_turn()
        self.state.pending = None
        self.state.human_takeover = False

        import time
        import uuid

        from app import clock

        ended_at = clock.now().isoformat()
        sid = self.state.session_id
        await self._deps.session_repo.update_session_status(sid, "ended", ended_at)
        await self._deps.session_repo.write_event(
            sid, None, "session_ended", {"ended_by": ended_by}, ended_at
        )
        await self.outbox.send_json({
            "type": "session_ended",
            "id": str(uuid.uuid4()),
            "ts": int(time.time() * 1000),
            "turn_no": None,
            "payload": {"session_id": sid, "ended_by": ended_by, "ended_at": ended_at},
        })
        return True

    async def close(self) -> None:
        """Close the session.

        Cancels current turn, waits up to 2s for background tasks,
        then cancels remaining background tasks.
        """
        self._closing = True

        # Cancel current turn
        await self._cancel_precheck()
        await self.cancel_current_turn()

        # Wait for background tasks (up to 2s)
        if self._background:
            logger.debug(
                f"Waiting for {len(self._background)} background tasks "
                f"(session {self.state.session_id})"
            )
            done, pending = await asyncio.wait(self._background, timeout=2.0)

            if pending:
                logger.warning(
                    f"Cancelling {len(pending)} background tasks "
                    f"(session {self.state.session_id})"
                )
                for task in pending:
                    task.cancel()

                await asyncio.gather(*pending, return_exceptions=True)

        # Close outbox
        await self.outbox.close()

        logger.info(f"Session {self.state.session_id} closed")


def generate_session_id() -> str:
    """Generate a random session ID."""
    return f"sess_{secrets.token_urlsafe(16)}"
