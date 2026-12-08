"""Turn pipeline per §12.3 — full implementation for T16.

ASR → guard → agent graph → TTS, with TaskGroup, exception handling,
memory write, and trace finalization.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from app import clock
from app.agent.state import GraphState
from app.memory.privacy import filter as filter_for_memory, redact_pii
from app.observability.trace import Span, Trace
from app.protocol.errors import DomainError, ProviderError
from app.protocol.views import profile_view_from_context
from app.providers.base import AsrResult
from app.runtime.latency import record_completed_turn
from app.voice.asr_lang import choose_asr_lang
from app.voice.dialect import arbitrate_dialect, needs_dialect_check
from app.voice.hints import build_hints
from app.voice.language import (
    correct_asr_lang,
    decide_langs,
    detect_confirmation,
    detect_lang,
    detect_switch_request,
    is_short,
)
from app.voice.normalize import normalize_transcript
from app.voice.script import transcript_display_text
from app.voice.speech import SpeechOutput

if TYPE_CHECKING:
    from app.runtime.session import SessionState

logger = logging.getLogger(__name__)

# Silence and background noise come back from ASR as an empty string or as
# bare punctuation.
_BLANK_TRANSCRIPT_CHARS = " 。，,.!?！？"

# A preempted, unanswered utterance older than this no longer belongs to
# the caller's next sentence.
CARRY_MAX_AGE_S = 30.0

# Fallbacks for harnesses whose settings object predates these fields.
# See Settings.turn_hold_ms / speech_end_ms for what they mean.
TURN_HOLD_MS = 1500
SPEECH_END_MS = 700


@dataclass
class Carry:
    """A preempted utterance waiting to lead the next turn.

    ``shown`` records whether its bubble already reached the client: a clip
    held for a continuation has none, so the merged turn must display both
    halves instead of only the newest clip.
    """

    text: str
    at: float
    shown: bool


def is_blank_transcript(text: str) -> bool:
    """True when a transcript carries no words at all."""
    return not text.strip().strip(_BLANK_TRANSCRIPT_CHARS)


def live_pending_view(action_service: Any, session_id: str) -> dict | None:
    """The confirmation card the client should show right now.

    Every state event carries this and the client replaces its card with it,
    so it must come from the action service (the only holder of proposed
    actions); a None here wipes a card that still awaits the caller.
    """
    if action_service is None:
        return None
    pending = action_service.get_pending(session_id)
    if pending is None or pending.status != "pending":
        return None
    return pending.view.model_dump()


# Map confirm() DomainError codes to the template the caller should hear.
ACTION_ERROR_TEMPLATES = {
    "SLOT_TAKEN": "result_failed_slot_taken",
    "CANCEL_TOO_LATE": "result_failed_too_late",
    "ACTION_EXPIRED": "action_expired",
}


def _split_start(start: str) -> tuple[str, str]:
    """Split an ISO slot start into (date, HH:MM) for result templates."""
    if "T" not in start:
        return start, ""
    date_part, time_part = start.split("T", 1)
    return date_part, time_part[:5]


def _clinic_display_name(clinic_data: dict, section: str, entry_id: str | None, lang: str) -> str:
    """Look up a clinic entry's (doctor/branch/service) display name."""
    for entry in clinic_data.get(section, []):
        if entry.get("id") == entry_id:
            names = entry.get("name", {})
            return names.get(lang) or names.get("yue") or names.get("en") or (entry_id or "")
    return entry_id or ""


def build_action_result_speech(pending, lang: str, clinic_data: dict) -> tuple[str, dict]:
    """Choose the result_* template and vars for an executed pending action.

    Shared by the in-turn confirm fast path and the WS action_confirm
    handler (§12.2: after action_result, play the result template).
    """
    payload = pending.payload
    kind = pending.kind
    if kind == "book":
        # _execute_book appends the reference as the last view line.
        ref = next(
            (line.value for line in pending.view.lines if line.label == "Reference"),
            "",
        )
        date_str, time_str = _split_start(payload.get("start", ""))
        return "result_booked", {
            "ref": ref,
            "date": date_str,
            "time": time_str,
            "doctor_name": _clinic_display_name(clinic_data, "doctors", payload.get("doctor_id"), lang),
            "branch_name": _clinic_display_name(clinic_data, "branches", payload.get("branch_id"), lang),
        }
    if kind == "reschedule":
        date_str, time_str = _split_start(payload.get("start", ""))
        return "result_rescheduled", {
            "ref": payload.get("ref", ""),
            "date": date_str,
            "time": time_str,
            "doctor_name": _clinic_display_name(clinic_data, "doctors", payload.get("doctor_id"), lang),
            "branch_name": _clinic_display_name(clinic_data, "branches", payload.get("branch_id"), lang),
        }
    if kind == "cancel":
        return "result_cancelled", {"ref": payload.get("ref", "")}
    if kind == "profile_update":
        return "result_profile_saved", {
            "preferred_call": payload.get("preferred_call") or payload.get("name") or "",
        }
    return "result_forgotten", {}


class _NoVocabClinic:
    """Fallback when clinic.json cannot be loaded: no static hints."""

    def vocab(self) -> list[str]:
        return []


class _SpeechOutbox:
    """Adapter: SpeechOutput expects deps.outbox.{emit,emit_state,emit_error,send_bytes}.

    Routes JSON events through the runtime emit fn and binary frames through
    the session Outbox so ordering is preserved.
    """

    def __init__(self, emit_fn, send_bytes_fn, state_builder):
        self._emit_fn = emit_fn
        self._send_bytes_fn = send_bytes_fn
        self._state_builder = state_builder

    async def emit(self, event_type: str, payload: dict, turn_no: int | None = None) -> None:
        await self._emit_fn(event_type, payload, turn_no)

    async def emit_state(self, phase: str) -> None:
        await self._emit_fn("state", self._state_builder(phase), None)

    async def emit_error(self, code: str, message: str, extra: dict | None = None) -> None:
        payload = {"code": code, "message": message, "retryable": False}
        if extra:
            payload.update(extra)
        await self._emit_fn("error", payload, None)

    async def send_bytes(self, frame: bytes) -> None:
        await self._send_bytes_fn(frame)


class _SpeechDeps:
    """Expose base deps plus the outbox adapter for SpeechOutput."""

    def __init__(self, base_deps, outbox: _SpeechOutbox):
        self._base = base_deps
        self.outbox = outbox

    def __getattr__(self, name):
        return getattr(self._base, name)


@dataclass
class TextInput:
    """Text input from user."""

    text: str
    is_audio: bool = False


@dataclass
class AsrOutcome:
    """One clip's transcription, before any per-turn language decision."""

    result: AsrResult
    text: str  # normalized; "" when below the confidence gate
    spec_label: str | None
    asr_ms: int
    hints_count: int
    finalized_at: float
    flags: list[str] = field(default_factory=list)
    lang_trace: dict[str, Any] = field(default_factory=dict)


@dataclass
class AudioInput:
    """Audio input from user."""

    wav: bytes
    is_audio: bool = True
    # Already transcribed by the streamline follow-up check.
    asr: AsrOutcome | None = None
    # The clip came right after a barge-in; blank means echo cut the reply.
    after_barge_in: bool = False


@dataclass
class TurnContext:
    """Context for one turn execution."""

    turn_id: str
    turn_no: int
    session: "SessionState"
    user_text: str = ""
    user_lang: str = "en"
    reply_lang: str = "en"
    now: datetime = field(default_factory=lambda: clock.now())

    # Event emitter: async (event_type, payload) -> None, set by the pipeline
    emit_fn: Any = None

    # Speech output
    speech: "SpeechOutput | None" = None

    # Tracking
    assistant_visible: str = ""  # Concatenated visible text for history
    issued_labels: dict[str, tuple[str, str]] = field(default_factory=dict)  # label -> (kind, item_id)
    safety_hit: bool = False
    cancelled: bool = False
    memory_write_eligible: bool = False
    # Set once user_text is final (or the clip proved blank).
    transcribed: asyncio.Event = field(default_factory=asyncio.Event)
    # True once the caller's bubble has been sent for this turn.
    transcript_shown: bool = False

    # Trace
    trace: Trace = field(default_factory=lambda: Trace(
        turn_id="",
        session_id="",
        turn_no=0,
        input_mode="text",
    ))

    # Final state
    final_state: dict | None = None

    # Milestone timestamps are wall-clock seconds (time.time()).
    # barge_in_server_ms is a duration, in milliseconds.
    timings: dict[str, float] = field(default_factory=dict)

    async def emit(self, event_type: str, payload: dict) -> None:
        """Emit event through the runtime's emit function (envelope built there)."""
        if self.emit_fn is None:
            raise RuntimeError("TurnContext.emit_fn not wired by pipeline")
        await self.emit_fn(event_type, payload)


@dataclass
class Dependencies:
    """Dependencies for turn execution."""

    settings: Any
    llm: Any
    asr: Any
    tts: Any
    embedder: Any
    profile_store: Any
    soft_memory: Any
    action_service: Any
    router: Any
    skill_registry: Any
    tool_registry: Any
    knowledge_index: Any
    clinic_data: dict
    guard: Any


class TurnPipeline:
    """Full turn pipeline per §12.3.

    Replaces T05 placeholder with:
    - ASR with retry
    - Language detection
    - Safety guard
    - Agent graph execution
    - SpeechOutput with TTS worker in TaskGroup
    - History commit
    - Background memory write
    - Trace finalization
    """

    def __init__(self, session_state: "SessionState", emit_fn, deps: Dependencies, history, outbox=None, spawn_background_fn=None):
        """Initialize turn pipeline.

        Args:
            session_state: Current session state
            emit_fn: Async function to emit events
            deps: Dependencies (providers, services, etc.)
            history: History manager
            outbox: Session Outbox (for binary TTS frames)
            spawn_background_fn: Optional function to spawn background tasks
        """
        self.session = session_state
        self.emit = emit_fn
        self.deps = deps
        self.history = history
        self.outbox = outbox
        self.turn_no = 0
        self._clinic: Any = None
        self._spawn_background_fn = spawn_background_fn or self._spawn_background
        self._completed_turn_timings: dict[int, dict[str, float]] = {}
        self.active_turn: TurnContext | None = None
        # Set by the session while a new user utterance preempts the turn.
        # A preempted turn that never answered hands its text to the next
        # turn instead of history, so a sentence split by a pause reaches
        # the router and LLM as one request.
        self.carry_on_cancel = False
        self._carry: Carry | None = None

    def _get_clinic(self):
        """Load the Clinic domain object once (deps.clinic_data is a raw dict)."""
        if self._clinic is None:
            try:
                from app.domain.clinic import load_clinic
                self._clinic = load_clinic()
            except Exception:
                logger.warning("load_clinic failed; ASR hints will be empty")
                self._clinic = _NoVocabClinic()
        return self._clinic

    @staticmethod
    def _spawn_background(coro) -> None:
        """Fire-and-forget background task; log failures instead of raising."""
        task = asyncio.create_task(coro)

        def _log(t: asyncio.Task) -> None:
            if not t.cancelled() and t.exception() is not None:
                logger.error("Background task failed", exc_info=t.exception())

        task.add_done_callback(_log)

    async def _send_bytes(self, frame: bytes) -> None:
        """Send a binary frame via the session outbox (no-op without one)."""
        if self.outbox is None:
            logger.warning("No outbox attached; dropping binary frame")
            return
        await self.outbox.send_bytes(frame)

    def _hold_remaining_s(self, turn: TurnContext) -> float:
        """Seconds left of the caller's pause window.

        The caller fell silent ``speech_end_ms`` before the clip closed, so
        that silence counts towards the window and the ASR runs inside the
        remainder: a finished sentence usually waits far less than the full
        window, and often not at all.
        """
        settings = self.deps.settings
        hold_s = getattr(settings, "turn_hold_ms", TURN_HOLD_MS) / 1000
        endpoint_s = getattr(settings, "speech_end_ms", SPEECH_END_MS) / 1000
        stopped_at = turn.timings["speech_end"] - endpoint_s
        return stopped_at + hold_s - time.time()

    def _answers_pending_card(self, utterance: str) -> bool:
        """Is this short clip a yes/no to a card, rather than a hesitation?

        "嗯" is both a hesitation sound and a confirmation word, so it may
        only be held while no card is waiting for an answer.
        """
        if detect_confirmation(utterance) is None:
            return False
        action_service = getattr(self.deps, "action_service", None)
        return live_pending_view(action_service, self.session.session_id) is not None

    def _take_carry(self) -> Carry | None:
        """Pop the preempted turn's text if it is recent enough to continue."""
        carry, self._carry = self._carry, None
        if carry is None or time.monotonic() - carry.at > CARRY_MAX_AGE_S:
            return None
        return carry

    async def transcribe(self, wav: bytes) -> AsrOutcome:
        """ASR stage shared by the turn and the streamline follow-up check.

        Language spec, transcription with one retry, normalization, the
        confidence gate, and Mandarin/Cantonese arbitration. No events are
        emitted and no turn state is touched.
        """
        asr_start = int(time.time() * 1000)
        hints = build_hints(
            self._get_clinic(),
            self.session.patient,
            self.deps.settings.asr_hints_limit if hasattr(self.deps.settings, 'asr_hints_limit') else 10,
        )
        spec = choose_asr_lang(
            self.session.lang_mode,
            self.session.patient.lang_pref if self.session.patient else None,
            self.session.last_user_lang,
            self.deps.asr.supports_auto_lang,
        )
        try:
            result = await asyncio.wait_for(
                self.deps.asr.transcribe(wav, spec, hints),
                timeout=10.0,
            )
        except asyncio.TimeoutError:
            # Retry once
            result = await asyncio.wait_for(
                self.deps.asr.transcribe(wav, spec, hints),
                timeout=10.0,
            )

        flags: list[str] = []
        text = normalize_transcript(result.text)

        # ASR hallucination gate: noise or speaker echo comes back
        # as short garbage text at low confidence. Below the gate
        # it counts as no speech at all — no bubble, no LLM turn.
        if (
            text
            and result.confidence is not None
            and result.confidence < self.deps.settings.asr_min_confidence
        ):
            logger.info(
                "ASR below confidence gate (%.2f < %.2f): %r",
                result.confidence,
                self.deps.settings.asr_min_confidence,
                text,
            )
            flags.append("asr_below_confidence_gate")
            text = ""

        # Auto has no single forced locale.
        lang_trace: dict[str, Any] = {
            "asr_spec": "auto" if spec.mode == "auto" else spec.lang,
            "asr_reported": result.lang,
        }
        if (
            text
            and spec.mode == "auto"
            and needs_dialect_check(result.lang, text, self.session.last_user_lang)
        ):
            arbitrated, info = await arbitrate_dialect(self.deps.asr, wav, hints, result)
            lang_trace["dialect_check"] = info
            if arbitrated is not result:
                result = arbitrated
                text = normalize_transcript(result.text)

        return AsrOutcome(
            result=result,
            text=text,
            spec_label=lang_trace["asr_spec"],
            asr_ms=int(time.time() * 1000) - asr_start,
            hints_count=len(hints),
            finalized_at=time.time(),
            flags=flags,
            lang_trace=lang_trace,
        )

    async def run(self, inp: TextInput | AudioInput) -> None:
        """Run one turn through full pipeline per §12.3.

        Args:
            inp: User input (text or audio)
        """
        self.turn_no += 1
        turn_id = f"turn_{uuid.uuid4().hex[:12]}"

        # Create turn context
        turn = TurnContext(
            turn_id=turn_id,
            turn_no=self.turn_no,
            session=self.session,
            now=clock.now(),
            emit_fn=self.emit,
        )

        # Initialize trace
        turn.trace = Trace(
            turn_id=turn_id,
            session_id=self.session.session_id,
            turn_no=self.turn_no,
            input_mode="audio" if inp.is_audio else "text",
        )

        if self.session.ingress_timings:
            turn.timings.update(self.session.ingress_timings)
            self.session.ingress_timings.clear()
        # The pause window is measured from the end of the clip, so a turn
        # started without the WebSocket layer still needs an anchor.
        turn.timings.setdefault("speech_end", time.time())

        self.active_turn = turn
        pipeline_start_ms = int(time.time() * 1000)
        asr_reported = None

        try:
            async with asyncio.TaskGroup() as tg:
                # Determine fallback reply language. The caller's explicit
                # language request (requested_lang) outranks the per-turn
                # last_user_lang, mirroring decide_langs' sticky override.
                fallback_lang = (
                    self.session.lang_mode
                    if self.session.lang_mode != "auto"
                    else self.session.requested_lang
                    or self.session.last_user_lang
                    or (self.session.patient.lang_pref if self.session.patient else None)
                    or "yue"
                )

                # Initialize SpeechOutput (deps wrapped with outbox adapter)
                speech_deps = _SpeechDeps(
                    self.deps,
                    _SpeechOutbox(self.emit, self._send_bytes, self._build_state),
                )

                # Create write callback for assistant messages
                async def write_assistant_msg(seq, text, lang, labels, sender_type="ai"):
                    await self._write_assistant_message(turn, seq, text, lang, labels, sender_type)

                speech = SpeechOutput(turn, speech_deps, fallback_lang, write_assistant_msg, self.session.human_takeover)
                turn.speech = speech

                # Start TTS worker in TaskGroup
                tg.create_task(speech.worker())

                # Phase 1: ASR (if audio)
                if inp.is_audio:
                    await self.emit("state", self._build_state("transcribing"))
                    asr = inp.asr if inp.asr is not None else await self.transcribe(inp.wav)
                    result = asr.result
                    text = asr.text
                    turn.timings["asr_finalized"] = asr.finalized_at
                    turn.trace.metrics["asr_ms"] = asr.asr_ms
                    turn.trace.hints_count = asr.hints_count
                    turn.trace.hints_used = self.deps.asr.supports_hints
                    turn.trace.flags.extend(asr.flags)
                    turn.trace.lang.update(asr.lang_trace)
                    turn.trace.transcript = redact_pii(result.text)
                    asr_reported = result.lang
                    # Correct the recognizer's Chinese label from script
                    # evidence, and keep an established Mandarin/Cantonese
                    # conversation from flipping on a turn that carries no
                    # evidence for the other dialect.
                    if self.session.lang_mode == "auto":
                        asr_reported = correct_asr_lang(
                            asr_reported, text, self.session.last_user_lang
                        )
                        if asr_reported != result.lang:
                            turn.trace.lang["asr_corrected"] = asr_reported

                    # Check low confidence
                    if result.confidence and result.confidence < 0.7:
                        turn.trace.flags.append("asr_low_confidence")

                else:
                    # Text input
                    await self.emit("state", self._build_state("thinking"))
                    text = normalize_transcript(inp.text)
                    turn.trace.transcript = redact_pii(text)

                # Check empty input. An empty clip carries no language
                # evidence (Azure labels silence/noise "en"), so prefer the
                # language the session has been using; fall back to the ASR
                # label on the first turn.
                if is_blank_transcript(text):
                    turn.transcribed.set()
                    if inp.is_audio:
                        await turn.emit("transcript_final", {"text": "", "lang": result.lang})
                        empty_lang = self.session.last_user_lang or asr_reported
                        if empty_lang:
                            speech.set_reply_lang(empty_lang)
                    self.session.consecutive_empty += 1
                    # Streamline: a blank clip right after a barge-in means
                    # echo cut the reply off. Put the open question back once
                    # instead of leaving the caller in silence.
                    reprompt = None
                    if (
                        inp.is_audio
                        and inp.after_barge_in
                        and self.session.voice_mode == "streamline"
                        and self.session.consecutive_empty == 1
                    ):
                        reprompt = self.history.last_assistant_question(speech.reply_lang)
                    if reprompt:
                        turn.trace.flags.append("barge_in_echo_reprompt")
                        await speech.say_verbatim(reprompt)
                        await speech.finish()
                        return
                    # Continuous mode: an empty clip means the VAD fired on
                    # noise or echo, not a deliberate attempt to speak — never
                    # answer those with a spoken reprompt, just keep listening.
                    # Push-to-talk keeps the first-time reprompt because a tap
                    # with no speech IS user feedback; later taps stay silent.
                    silent = (
                        self.session.voice_mode == "streamline"
                        or self.session.consecutive_empty > 1
                    )
                    if silent:
                        turn.trace.flags.append("asr_empty_suppressed")
                    else:
                        await speech.say_template("asr_empty")
                        # Nothing was said, so the conversation has not moved on:
                        # put the open question back instead of ending on a dead
                        # "I didn't catch that".
                        reprompt = self.history.last_assistant_question(speech.reply_lang)
                        if reprompt:
                            await speech.say_verbatim(reprompt)
                    await speech.finish()
                    return
                # A real utterance arrived: the silent streak is over.
                self.session.consecutive_empty = 0

                # The latest clip alone answers a confirmation card; the
                # merged text (with a preempted, unanswered utterance in
                # front) drives language, safety, routing and the LLM.
                utterance = text
                carried = self._take_carry()
                carried_unshown = False
                if carried:
                    text = f"{carried.text} {text}"
                    turn.trace.flags.append("merged_followup")
                    carried_unshown = not carried.shown

                # Phase 2: Language detection
                # An explicit switch request ("您说普通话吗") sticks for the
                # rest of the session; without this the next per-turn
                # detection silently reverts to the profile language.
                requested = detect_switch_request(text)
                if requested is not None:
                    self.session.requested_lang = requested
                user_lang, reply_lang, conflict = decide_langs(
                    self.session.lang_mode,
                    asr_reported,
                    text,
                    self.session.last_user_lang,
                    self.session.patient.lang_pref if self.session.patient else None,
                    sticky_lang=self.session.requested_lang,
                )

                turn.user_text = text
                turn.user_lang = user_lang
                turn.reply_lang = reply_lang
                turn.transcribed.set()

                # Update speech with final reply_lang
                speech.set_reply_lang(reply_lang)

                # Store in trace
                turn.trace.lang["user_lang"] = user_lang
                turn.trace.lang["reply_lang"] = reply_lang
                if conflict:
                    turn.trace.lang["conflict"] = conflict
                    turn.trace.flags.append("lang_conflict")

                # Update session last_user_lang
                self.session.last_user_lang = user_lang

                # Endpointing is acoustic: a pause to think closes the clip
                # exactly like a finished thought, so answering straight away
                # talks over a caller who was only hesitating. Give every
                # utterance the rest of its pause window; a clip arriving
                # during it preempts this turn, and the two halves merge into
                # one request. No bubble yet, so the merge shows one line.
                if (
                    inp.is_audio
                    and self.session.voice_mode == "streamline"
                    and not self._answers_pending_card(utterance)
                ):
                    remaining = self._hold_remaining_s(turn)
                    if remaining > 0:
                        turn.trace.flags.append("turn_hold")
                        turn.timings["hold_ms"] = remaining * 1000
                        await asyncio.sleep(remaining)

                # The bubble shows only this clip, in the script of the
                # language the caller spoke (Mandarin → Simplified, Cantonese
                # → Traditional), decided above so a switch request like
                # "你能用普通話回答我嗎" renders in Simplified. The raw text
                # stays untouched for the LLM.
                if inp.is_audio:
                    shown = transcript_display_text(
                        text if carried_unshown else result.text,
                        self.session.lang_mode,
                        user_lang,
                        self.session.last_user_lang,
                    )
                else:
                    shown = utterance
                await turn.emit("transcript_final", {"text": shown, "lang": user_lang})
                turn.transcript_shown = True
                self._spawn_background_fn(
                    self._write_user_message(turn, shown, user_lang)
                )

                # Fast path: resolve a pending confirmation card from the
                # caller's spoken/typed answer. The readback says "press
                # Confirm", but a voice caller answers in words ("确认"/"好").
                # Without this the text goes to the LLM, which claims the
                # booking is done while no action ever executes.
                if not self.session.human_takeover:
                    confirmation = detect_confirmation(utterance)
                    if confirmation is not None:
                        pending = self.deps.action_service.get_pending(
                            self.session.session_id
                        )
                        if pending is not None and pending.status == "pending":
                            if confirmation == "confirm":
                                await self._confirm_pending_action(turn, pending)
                            else:
                                await self._cancel_pending_action(turn, pending)
                            await speech.finish()
                            return
                        if pending is not None and pending.status == "expired":
                            # Tell the caller once, then drop the stale action
                            # so a later "好" doesn't repeat the message.
                            self.deps.action_service.discard(
                                self.session.session_id
                            )
                            await speech.say_template("action_expired")
                            await speech.finish()
                            return

                # Phase 3: Safety guard
                await self.emit("state", self._build_state("thinking"))

                hit = self.deps.guard.check(text)
                if hit:
                    turn.safety_hit = True
                    turn.trace.flags.append(f"safety_{hit.reason}")
                    await speech.say_template(hit.template)
                    await self._create_handoff(turn, hit.reason, text)
                    await speech.finish()
                    return

                # Phase 4: Run agent graph
                final_state = await self._run_graph(turn)
                turn.final_state = final_state

                # Phase 5: Finish speech
                await speech.finish()

        except* asyncio.CancelledError:
            turn.cancelled = True
            turn.trace.flags.append("cancelled")
            raise

        except* (ProviderError, DomainError) as eg:
            # Expected errors
            await self._handle_errors(turn, eg)

        finally:
            turn.transcribed.set()
            # Commit to history, unless a new utterance preempted this turn
            # before it said anything: its text then leads the next turn.
            if (
                turn.cancelled
                and self.carry_on_cancel
                and turn.user_text.strip()
                and not turn.assistant_visible.strip()
            ):
                self._carry = Carry(
                    turn.user_text, time.monotonic(), turn.transcript_shown
                )
            else:
                self.history.commit(turn)

            # Schedule memory write if eligible
            if turn.final_state and turn.memory_write_eligible:
                patient_id = turn.final_state.get("patient")
                if patient_id and hasattr(patient_id, "patient_id"):
                    patient_id = patient_id.patient_id
                    user_text = turn.user_text
                    assistant_visible = turn.assistant_visible

                    # Filter for privacy
                    filtered_user = filter_for_memory(user_text)
                    filtered_assistant = filter_for_memory(assistant_visible)

                    # Spawn background write
                    self._spawn_background_fn(
                        self._write_memory(patient_id, filtered_user, filtered_assistant, turn)
                    )

            # Finish trace
            await self._finish_trace(turn, pipeline_start_ms)

            if (
                not turn.cancelled
                and self.deps.settings.continuous_mode
                and inp.is_audio
            ):
                await turn.emit(
                    "turn_end",
                    {"turn_no": turn.turn_no, "auto_restart": True},
                )

            # Update session last_turn_at
            self._spawn_background_fn(self._update_session_last_turn(turn.session.session_id))

            # Return to idle. Drop the live-turn pointer even if the client
            # is already gone, so a late barge-in cannot stamp a finished turn.
            try:
                await self.emit("state", self._build_state("idle"))
            finally:
                if self.active_turn is turn:
                    self.active_turn = None

    async def _run_graph(self, turn: TurnContext) -> dict:
        """Run agent graph (LangGraph or backup executor)."""
        from app.agent.state import GraphState

        # Build initial state
        initial: GraphState = {
            "user_text": turn.user_text,
            "user_lang": turn.user_lang,
            "reply_lang": turn.reply_lang,
            "asr_low_confidence": "asr_low_confidence" in turn.trace.flags,
        }

        # Build config
        config = {
            "configurable": {
                "turn": turn,
                "deps": self.deps,
                "history": self.history,
            },
            "recursion_limit": 12,
        }

        # Choose executor
        if self.deps.settings.use_langgraph:
            # Use LangGraph
            from app.agent.graph import build_graph

            graph = build_graph()
            if graph:
                final = await graph.ainvoke(initial, config=config)
            else:
                # LangGraph not available, fall back
                logger.warning("LangGraph not available, using backup executor")
                from app.agent.runner import run_without_langgraph

                final = await run_without_langgraph(initial, config)
        else:
            # Use backup executor
            from app.agent.runner import run_without_langgraph

            final = await run_without_langgraph(initial, config)

        return final

    async def _confirm_pending_action(self, turn: TurnContext, pending) -> None:
        """Execute a pending action the caller just confirmed in words.

        Emits action_result (protocol shape) and speaks the result template;
        DomainError outcomes (slot taken, expired, …) speak their own
        template instead of crashing the turn.
        """
        try:
            result = await self.deps.action_service.confirm(
                self.session,
                pending.action_id,
                pending.version,
                pending.payload_hash,
            )
        except DomainError as e:
            await turn.emit("action_result", {
                "action_id": pending.action_id,
                "version": pending.version,
                "kind": pending.kind,
                "ok": False,
                "view": None,
                "error_code": e.code,
            })
            template = ACTION_ERROR_TEMPLATES.get(e.code, "error_generic")
            await turn.speech.say_template(template)
            return

        self.session.pending = None
        await turn.emit("action_result", {
            "action_id": pending.action_id,
            "version": pending.version,
            "kind": pending.kind,
            "ok": True,
            "view": result.get("view"),
            "error_code": None,
        })
        template, vars_dict = build_action_result_speech(
            pending, turn.reply_lang, getattr(self.deps, "clinic_data", None) or {}
        )
        await turn.speech.say_template(template, vars_dict, vars_dict)

    async def _cancel_pending_action(self, turn: TurnContext, pending) -> None:
        """Cancel a pending action the caller just rejected in words."""
        try:
            await self.deps.action_service.cancel(self.session, pending.action_id)
        except DomainError:
            await turn.speech.say_template("error_generic")
            return
        self.session.pending = None
        await turn.emit("action_updated", {
            "action_id": pending.action_id,
            "status": "cancelled",
        })
        await turn.speech.say_template("action_cancelled_by_user")

    async def run_system_turn(self, template_key: str, vars_dict: dict, lang: str) -> None:
        """Play a result template as its own turn (§12.2 action_confirm/cancel).

        The action_confirm/action_cancel WS events arrive between turns, so
        there is no live SpeechOutput to speak through; this creates one.
        """
        self.turn_no += 1
        turn = TurnContext(
            turn_id=f"sys_{uuid.uuid4().hex[:12]}",
            turn_no=self.turn_no,
            session=self.session,
            user_text="",
            user_lang=lang,
            reply_lang=lang,
            now=clock.now(),
            emit_fn=self.emit,
        )
        turn.trace = Trace(
            turn_id=turn.turn_id,
            session_id=self.session.session_id,
            turn_no=self.turn_no,
            input_mode="text",
        )

        speech_deps = _SpeechDeps(
            self.deps,
            _SpeechOutbox(self.emit, self._send_bytes, self._build_state),
        )

        async def write_msg(seq, text, msg_lang, labels, sender_type="ai"):
            await self._write_assistant_message(turn, seq, text, msg_lang, labels, sender_type)

        speech = SpeechOutput(turn, speech_deps, lang, write_msg, self.session.human_takeover)
        try:
            async with asyncio.TaskGroup() as tg:
                tg.create_task(speech.worker())
                await speech.say_template(template_key, vars_dict, vars_dict)
                await speech.finish()
        except Exception:
            logger.exception("System turn playback failed")

    async def _handle_errors(self, turn: TurnContext, eg: BaseExceptionGroup):
        """Handle expected errors (ProviderError, DomainError)."""
        # Log first exception
        first_exc = eg.exceptions[0]
        logger.error(f"Turn error: {first_exc}")

        # Try to emit error template through speech
        if turn.speech:
            try:
                await turn.speech.say_template("error_generic")
            except Exception:
                # Speech worker might have died, emit JSON error directly
                await turn.emit("error", {
                    "code": "INTERNAL",
                    "message": str(first_exc),
                    "retryable": False,
                    "turn_no": turn.turn_no,
                })

        # Record in trace
        if isinstance(first_exc, ProviderError):
            turn.trace.error_code = first_exc.code
        elif isinstance(first_exc, DomainError):
            turn.trace.error_code = first_exc.code
        else:
            turn.trace.error_code = "INTERNAL"

    async def _create_handoff(self, turn: TurnContext, reason: str, text: str):
        """Create handoff record for safety hits."""
        from app.agent.graph import create_handoff

        await create_handoff(turn, self.deps, reason=reason, history=self.history)

    async def _write_memory(self, patient_id: str, user_text: str, assistant_text: str, turn: TurnContext):
        """Background memory write."""
        try:
            turn.trace.memory["write_scheduled"] = True

            await self.deps.soft_memory.add_turn(patient_id, user_text, assistant_text)

            turn.trace.memory["write_result"] = "ok"
        except Exception as e:
            logger.exception("Memory write failed")
            turn.trace.memory["write_result"] = "failed"
            turn.trace.flags.append("memory_write_failed")

    async def _finish_trace(self, turn: TurnContext, pipeline_start_ms: int):
        """Finalize trace and emit turn_summary."""
        pipeline_end_ms = int(time.time() * 1000)
        turn.trace.metrics["total_ms"] = pipeline_end_ms - pipeline_start_ms

        snapshot = dict(turn.timings)
        self._completed_turn_timings[turn.turn_no] = snapshot
        record_completed_turn(turn.turn_no, snapshot)

        # Emit turn_summary
        await turn.emit("turn_summary", {
            "summary": {
                "turn_no": turn.turn_no,
                "turn_id": turn.turn_id,
                "skill": turn.final_state.get("skill") if turn.final_state else None,
                "route_method": turn.final_state.get("route_method") if turn.final_state else None,
                "metrics": turn.trace.metrics,
                "tokens": turn.trace.tokens,
                "cost_usd_est": self._estimate_cost(turn.trace.tokens),
                "flags": turn.trace.flags,
                "error_code": turn.trace.error_code,
                "timings": turn.timings,
            }
        })

        # Spawn background DB write (simplified: just log it)
        self._spawn_background_fn(self._write_trace_db(turn))

    async def _write_trace_db(self, turn: TurnContext):
        """Write trace to database (background)."""
        try:
            await self.deps.repo.execute(
                """INSERT INTO traces (turn_id, session_id, created_at, json)
                   VALUES (?, ?, ?, ?)""",
                (turn.trace.turn_id, turn.trace.session_id, turn.now.isoformat(), turn.trace.model_dump_json()),
            )
        except Exception as e:
            logger.error(f"Failed to write trace {turn.trace.turn_id}: {e}", exc_info=True)
            # Add flag to trace (though it's already emitted)
            if turn.trace.flags and "db_write_failed" not in turn.trace.flags:
                turn.trace.flags.append("db_write_failed")

    async def _write_user_message(self, turn: TurnContext, text: str, lang: str):
        """Write user message to database (background)."""
        try:
            await self.deps.session_repo.write_message(
                session_id=turn.session.session_id,
                turn_no=turn.turn_no,
                seq=0,
                role="user",
                text=text,
                lang=lang,
                source_labels=None,
                created_at=turn.now.isoformat(),
            )
        except Exception as e:
            logger.error(f"Failed to write user message: {e}", exc_info=True)

    async def _write_assistant_message(
        self,
        turn: TurnContext,
        seq: int,
        text: str,
        lang: str,
        source_labels: list[str],
        sender_type: str = "ai",
    ):
        """Write assistant message to database (background)."""
        try:
            await self.deps.session_repo.write_message(
                session_id=turn.session.session_id,
                turn_no=turn.turn_no,
                seq=seq,
                role="assistant",
                text=text,
                lang=lang,
                source_labels=source_labels,
                created_at=clock.now().isoformat(),
                sender_type=sender_type,
            )
        except Exception as e:
            logger.error(f"Failed to write assistant message: {e}", exc_info=True)

    async def _update_session_last_turn(self, session_id: str):
        """Update session's last_turn_at timestamp (background)."""
        try:
            await self.deps.session_repo.update_session_last_turn(
                session_id, clock.now().isoformat()
            )
        except Exception as e:
            logger.error(f"Failed to update session last_turn: {e}", exc_info=True)

    def _estimate_cost(self, tokens: dict) -> float | None:
        """Estimate cost from tokens."""
        # Placeholder: would use pricing config
        return None

    def _build_state(self, phase: str) -> dict:
        """Build state event payload."""
        return {
            "phase": phase,
            "lang_mode": self.session.lang_mode,
            "reply_lang": self.session.last_user_lang or "yue",
            "patient": profile_view_from_context(self.session.patient),
            "pending": live_pending_view(
                getattr(self.deps, "action_service", None), self.session.session_id
            ),
            "voice_mode": self.session.voice_mode,
        }

    async def send_human_reply(self, text: str) -> None:
        """Send a human receptionist reply directly (bypass AI, just emit + TTS).

        Called when human_takeover=True and receptionist sends text_input.
        Does not start a full turn - just emits assistant_sentence and synthesizes audio.

        Args:
            text: Human receptionist's message text
        """
        self.turn_no += 1
        turn_no = self.turn_no

        # Determine language for TTS (use last user lang or default to zh)
        reply_lang = self.session.last_user_lang or "zh"

        # Emit state: thinking -> speaking
        await self.emit("state", self._build_state("thinking"))

        # Create a minimal Turn object for speech synthesis
        from app.runtime.turn import TurnContext
        from app.observability.trace import Trace

        turn = TurnContext(
            turn_id=f"human_{turn_no}_{uuid.uuid4().hex[:8]}",
            turn_no=turn_no,
            session=self.session,
            user_text="",  # No user input for human replies
            user_lang=reply_lang,
            reply_lang=reply_lang,
            now=clock.now(),
        )
        turn.trace = Trace(
            turn_id=turn.turn_id,
            session_id=self.session.session_id,
            turn_no=turn_no,
            input_mode="text",
        )
        turn.emit = self.emit

        # Initialize speech deps
        speech_deps = _SpeechDeps(
            self.deps,
            _SpeechOutbox(self.emit, self.outbox.send_bytes if self.outbox else None, self._build_state),
        )

        # Create SpeechOutput with human_takeover=True
        async def write_msg(seq, msg_text, lang, labels, sender_type="human"):
            await self._write_assistant_message(turn, seq, msg_text, lang, labels, sender_type)

        speech = SpeechOutput(turn, speech_deps, reply_lang, write_msg, human_takeover=True)

        # Send the message directly through TTS
        try:
            async with asyncio.TaskGroup() as tg:
                # Start TTS worker
                tg.create_task(speech.worker())

                # Emit state: speaking
                await self.emit("state", self._build_state("speaking"))

                # Enqueue the human message for TTS
                await speech._enqueue_raw(text, text)  # display_text = spoken_text

                # Finish speech (flush queue)
                await speech.finish()

            # Emit state: idle
            await self.emit("state", self._build_state("idle"))

        except Exception as e:
            logger.exception(f"Human reply TTS failed: {e}")
            await self.emit("error", {
                "code": "HUMAN_REPLY_FAILED",
                "message": f"Failed to send human reply: {e}",
                "retryable": False,
                "turn_no": turn_no,
            })

