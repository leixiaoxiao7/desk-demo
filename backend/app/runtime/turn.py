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
from app.voice.asr_lang import choose_asr_lang
from app.voice.hints import build_hints
from app.voice.language import decide_langs, detect_lang, is_short
from app.voice.normalize import normalize_transcript
from app.voice.script import transcript_display_text
from app.voice.speech import SpeechOutput

if TYPE_CHECKING:
    from app.runtime.session import SessionState

logger = logging.getLogger(__name__)

# Silence and background noise come back from ASR as an empty string or as
# bare punctuation.
_BLANK_TRANSCRIPT_CHARS = " 。，,.!?！？"


def is_blank_transcript(text: str) -> bool:
    """True when a transcript carries no words at all."""
    return not text.strip().strip(_BLANK_TRANSCRIPT_CHARS)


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
class AudioInput:
    """Audio input from user."""

    wav: bytes
    is_audio: bool = True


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

    # Trace
    trace: Trace = field(default_factory=lambda: Trace(
        turn_id="",
        session_id="",
        turn_no=0,
        input_mode="text",
    ))

    # Final state
    final_state: dict | None = None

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

        pipeline_start_ms = int(time.time() * 1000)
        asr_reported = None

        try:
            async with asyncio.TaskGroup() as tg:
                # Determine fallback reply language
                fallback_lang = (
                    self.session.lang_mode
                    if self.session.lang_mode != "auto"
                    else self.session.last_user_lang
                    or (self.session.patient.lang_pref if self.session.patient else None)
                    or "yue"
                )

                # Initialize SpeechOutput (deps wrapped with outbox adapter)
                speech_deps = _SpeechDeps(
                    self.deps,
                    _SpeechOutbox(self.emit, self._send_bytes, self._build_state),
                )

                # Create write callback for assistant messages
                async def write_assistant_msg(seq, text, lang, labels):
                    await self._write_assistant_message(turn, seq, text, lang, labels)

                speech = SpeechOutput(turn, speech_deps, fallback_lang, write_assistant_msg, self.session.human_takeover)
                turn.speech = speech

                # Start TTS worker in TaskGroup
                tg.create_task(speech.worker())

                # Phase 1: ASR (if audio)
                if inp.is_audio:
                    await self.emit("state", self._build_state("transcribing"))

                    asr_start = int(time.time() * 1000)

                    # Build ASR hints
                    hints = build_hints(
                        self._get_clinic(),
                        self.session.patient,
                        self.deps.settings.asr_hints_limit if hasattr(self.deps.settings, 'asr_hints_limit') else 10,
                    )

                    # Choose ASR language spec
                    spec = choose_asr_lang(
                        self.session.lang_mode,
                        self.session.patient.lang_pref if self.session.patient else None,
                        self.session.last_user_lang,
                        self.deps.asr.supports_auto_lang,
                    )

                    # Transcribe with retry
                    try:
                        result = await asyncio.wait_for(
                            self.deps.asr.transcribe(inp.wav, spec, hints),
                            timeout=10.0,
                        )
                    except asyncio.TimeoutError:
                        # Retry once
                        result = await asyncio.wait_for(
                            self.deps.asr.transcribe(inp.wav, spec, hints),
                            timeout=10.0,
                        )

                    asr_end = int(time.time() * 1000)
                    turn.trace.metrics["asr_ms"] = asr_end - asr_start
                    turn.trace.hints_count = len(hints)
                    turn.trace.hints_used = self.deps.asr.supports_hints

                    text = normalize_transcript(result.text)

                    # Store ASR result in trace. Auto has no single forced locale.
                    turn.trace.lang["asr_spec"] = "auto" if spec.mode == "auto" else spec.lang
                    turn.trace.lang["asr_reported"] = result.lang
                    turn.trace.transcript = redact_pii(result.text)
                    asr_reported = result.lang
                    # Correct ASR misidentification using character heuristics.
                    # Only override when there's strong evidence:
                    # 1. ASR said zh-CN but Cantonese markers present → yue
                    # 2. ASR said zh-HK but simplified-only chars (no Cantonese markers) → zh
                    if self.session.lang_mode == "auto" and text and asr_reported in ("yue", "zh"):
                        script_lang = detect_lang(text)
                        # Only override zh → yue if Cantonese markers detected
                        if asr_reported == "zh" and script_lang == "yue":
                            # Check for strong Cantonese evidence (not just Traditional chars)
                            from app.voice.language import YUE_MARKERS, YUE_WORDS
                            has_yue_markers = any(c in YUE_MARKERS for c in text)
                            has_yue_words = any(w in text for w in YUE_WORDS)
                            if has_yue_markers or has_yue_words:
                                asr_reported = "yue"
                        # Only override yue → zh if simplified-only detected
                        elif asr_reported == "yue" and script_lang == "zh":
                            asr_reported = "zh"

                    # Transcript display script follows the language the caller
                    # spoke, mirroring the assistant display rule (Mandarin →
                    # Simplified, Cantonese → Traditional). The zh-HK recognizer
                    # transcribes Mandarin speech in Traditional characters. The
                    # raw text stays untouched for language detection and the LLM.
                    display_text = transcript_display_text(
                        result.text,
                        self.session.lang_mode,
                        asr_reported,
                        self.session.last_user_lang,
                    )

                    # Emit transcript
                    await turn.emit("transcript_final", {
                        "text": display_text,
                        "lang": result.lang,
                    })

                    # Write user message to DB. A blank transcript would
                    # replay as an empty bubble on every resume.
                    if not is_blank_transcript(text):
                        self._spawn_background_fn(self._write_user_message(turn, display_text, result.lang))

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
                    if inp.is_audio:
                        empty_lang = self.session.last_user_lang or asr_reported
                        if empty_lang:
                            speech.set_reply_lang(empty_lang)
                    await speech.say_template("asr_empty")
                    # Nothing was said, so the conversation has not moved on:
                    # put the open question back instead of ending on a dead
                    # "I didn't catch that".
                    reprompt = self.history.last_assistant_question(speech.reply_lang)
                    if reprompt:
                        await speech.say_verbatim(reprompt)
                    await speech.finish()
                    return

                # Phase 2: Language detection
                user_lang, reply_lang, conflict = decide_langs(
                    self.session.lang_mode,
                    asr_reported,
                    text,
                    self.session.last_user_lang,
                    self.session.patient.lang_pref if self.session.patient else None,
                )

                turn.user_text = text
                turn.user_lang = user_lang
                turn.reply_lang = reply_lang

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

                # Write user message to DB. The audio path wrote it right after
                # ASR; text input has no ASR step, so without this its user
                # messages never reach the database and are lost on resume.
                if not inp.is_audio:
                    self._spawn_background_fn(
                        self._write_user_message(turn, text, user_lang)
                    )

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
            # Commit to history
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

            # Update session last_turn_at
            self._spawn_background_fn(self._update_session_last_turn(turn.session.session_id))

            # Return to idle
            await self.emit("state", self._build_state("idle"))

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
        self, turn: TurnContext, seq: int, text: str, lang: str, source_labels: list[str]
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
            "patient": self.session.patient.model_dump() if self.session.patient else None,
            "pending": self.session.pending,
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
        async def write_msg(seq, msg_text, lang, labels):
            await self._write_assistant_message(turn, seq, msg_text, lang, labels)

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

