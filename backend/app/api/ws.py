"""WebSocket endpoint for real-time voice desk interaction."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, status

from app.audio.speaker import (
    blocks_turn,
    build_mismatch_payload,
    consume_speaker_audio,
)
from app.config import settings
from app.deps import get_deps
from app.protocol.errors import DomainError, ErrorCode
from app.protocol.events import CLIENT_EVENTS, PAYLOAD_MODELS, Envelope
from app.protocol.frames import KIND_CLIENT_AUDIO, unpack_frame
from app.runtime.latency import note_barge_in
from app.runtime.outbox import Outbox
from app.runtime.registry import SessionRegistry
from app.providers.azure_speaker import extract_embedding
from app.runtime.session import (
    SessionRuntime,
    SessionState,
    TextInput,
    generate_session_id,
)
from app.runtime.turn import (
    ACTION_ERROR_TEMPLATES,
    build_action_result_speech,
    live_pending_view,
)

logger = logging.getLogger(__name__)

router = APIRouter()

def _vad_config() -> dict[str, float | int]:
    """Thresholds for the client VAD. Playback uses a higher gate so speaker
    echo does not look like the user talking."""
    return {
        "noise_floor_multiplier": settings.noise_floor_multiplier,
        "speech_start_ms": 60,
        "speech_end_ms": settings.speech_end_ms,
        "barge_in_ms": 200,
        "playback_threshold_multiplier": settings.playback_threshold_multiplier,
        "playback_duration_ms": settings.barge_in_duration_ms,
    }


def _hello_capability_flags() -> dict[str, bool]:
    """Server-supported features; frontend chooses traditional vs streamline."""
    return {
        "continuous_mode": settings.continuous_mode,
        "barge_in_vad": settings.continuous_mode,
    }

# Global session registry
_registry = SessionRegistry(resume_timeout_s=settings.session_resume_s)


def get_registry() -> SessionRegistry:
    """Get the global session registry.

    Used by staff API to push updates to active sessions.

    Returns:
        SessionRegistry instance
    """
    return _registry


class RateLimiter:
    """Simple rate limiter for non-audio messages."""

    def __init__(self, max_per_sec: int = 20):
        self.max_per_sec = max_per_sec
        self.window = 1.0
        self.tokens = max_per_sec
        self.last_update = time.time()

    def check(self) -> bool:
        """Check if request is allowed. Returns True if allowed."""
        now = time.time()
        elapsed = now - self.last_update

        # Refill tokens based on elapsed time
        self.tokens = min(
            self.max_per_sec, self.tokens + elapsed * self.max_per_sec
        )
        self.last_update = now

        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


def _build_patient_view(patient: Any) -> dict[str, Any] | None:
    """Build the client-facing ProfileView from a profile context."""
    from app.protocol.views import profile_view_from_context

    return profile_view_from_context(patient)


async def _session_owner(sid: str) -> str | None:
    """Return the patient profile id that owns this session, if known."""
    existing = _registry.get(sid) or _registry.get_detached(sid)
    if existing and existing.state.patient_id:
        return existing.state.patient_id
    try:
        deps = get_deps()
        snapshot = await deps.session_repo.load_session(sid)
        if snapshot and snapshot.patient_id:
            return snapshot.patient_id
    except Exception:
        logger.warning("Failed to resolve session owner for %s", sid, exc_info=True)
    return None


async def _load_memory_items(deps: Any, patient_id: str) -> list[dict[str, Any]]:
    """Load this patient's soft memories for the memory panel."""
    try:
        memories = await deps.soft_memory.list(patient_id)
    except Exception:
        logger.warning("Failed to load memory for %s", patient_id, exc_info=True)
        return []

    return [
        {
            "item_id": hit.id,
            "kind": "soft",
            "text": hit.text,
            "created_at": hit.created_at,
        }
        for hit in memories
    ]


async def bind_patient(
    state: SessionState, deps: Any, patient_id: str
) -> bool:
    """Bind a signed-in patient to the session before the first turn.

    The phone front desk identifies callers mid-conversation through the
    ``identify_patient`` tool. A patient portal already knows who is calling,
    so without this the whole long-term memory layer (profile [P#] and soft
    memories [M#]) stays unreachable: ``load_context`` returns nothing while
    ``session.patient_id`` is None.
    """
    try:
        context = await deps.profile_store.get_context(patient_id)
    except Exception:
        logger.warning("Failed to load patient %s", patient_id, exc_info=True)
        return False

    if context is None:
        logger.warning("Session requested unknown patient %s", patient_id)
        return False

    # The profile's lang_pref is deliberately not copied into
    # last_user_lang: decide_langs already weighs it, and seeding it would
    # make a short first utterance ("Hello") answer in the stored language.
    state.patient_id = patient_id
    state.patient = context

    await deps.session_repo.update_session_patient(state.session_id, patient_id)
    logger.info("Session %s bound to patient %s", state.session_id, patient_id)
    return True


async def _send_patient_views(outbox: Outbox, state: SessionState, deps: Any) -> None:
    """Push the identified profile and its memories to the client."""
    patient_view = _build_patient_view(state.patient)
    if not patient_view or not state.patient_id:
        return

    await outbox.send_json({
        "type": "patient_identified",
        "id": f"patient_{time.time_ns()}",
        "ts": int(time.time() * 1000),
        "turn_no": None,
        "payload": {"profile": patient_view},
    })

    await outbox.send_json({
        "type": "memory_updated",
        "id": f"mem_{time.time_ns()}",
        "ts": int(time.time() * 1000),
        "turn_no": None,
        "payload": {
            "items": await _load_memory_items(deps, state.patient_id),
            "profile": patient_view,
        },
    })


async def _send_resume_views(
    outbox: Outbox,
    state: SessionState,
    deps: Any,
    messages: list[dict[str, Any]],
) -> None:
    """Replay state, patient, memory and conversation after a resume.

    Every resume path must send all four: the client keeps no conversation
    across page loads, so a resume without conversation_snapshot renders an
    empty transcript even while the server still holds the history.
    """
    patient_view = _build_patient_view(state.patient)

    await outbox.send_json({
        "type": "state",
        "id": f"state_{time.time_ns()}",
        "ts": int(time.time() * 1000),
        "turn_no": None,
        "payload": {
            "phase": "idle",
            "lang_mode": state.lang_mode,
            "reply_lang": state.last_user_lang,
            "patient": patient_view,
            # A resumed or reloaded page must get back a card still awaiting
            # confirmation; the view lives only in the action service.
            "pending": live_pending_view(
                getattr(deps, "action_service", None), state.session_id
            ),
            "voice_mode": state.voice_mode,
        },
    })

    if patient_view:
        await outbox.send_json({
            "type": "patient_identified",
            "id": f"patient_{time.time_ns()}",
            "ts": int(time.time() * 1000),
            "turn_no": None,
            "payload": {
                "profile": patient_view,
            },
        })

    memory_items: list[dict[str, Any]] = []
    if state.patient_id:
        memory_items = await _load_memory_items(deps, state.patient_id)

    await outbox.send_json({
        "type": "memory_updated",
        "id": f"mem_{time.time_ns()}",
        "ts": int(time.time() * 1000),
        "turn_no": None,
        "payload": {
            "items": memory_items,
            "profile": patient_view,
        },
    })

    await outbox.send_json({
        "type": "conversation_snapshot",
        "id": f"conv_{time.time_ns()}",
        "ts": int(time.time() * 1000),
        "turn_no": None,
        "payload": {
            "messages": [
                {
                    "role": msg["role"],
                    "text": msg["text"],
                    "lang": msg.get("lang"),
                    "turnNo": msg["turn_no"],
                    "index": msg["seq"],
                    "sourceLabels": msg.get("source_labels"),
                    "senderType": msg.get("sender_type") or "ai",
                }
                for msg in messages
            ],
        },
    })


def _queue_speaker_check(
    session: SessionRuntime,
    incoming: bytes | None,
    *,
    flush: bool,
) -> None:
    """Embed accumulated PCM when the buffer is long enough. Never blocks the turn."""
    if not settings.enable_speaker_recognition:
        return
    chunk = consume_speaker_audio(session.speaker_audio, incoming, flush=flush)
    if chunk is None:
        return
    session.spawn_background(_check_speaker_identity(session, chunk))


async def _check_speaker_identity(session: SessionRuntime, audio_pcm16: bytes) -> None:
    """Compare this clip to the session reference and emit speaker_mismatch."""
    try:
        embedding = await extract_embedding(audio_pcm16)
        profile = session.speaker_profile
        if profile.reference_embedding is None:
            profile.set_reference(embedding)
            return

        similarity = profile.check_similarity(embedding)
        action = settings.speaker_action
        payload = build_mismatch_payload(
            similarity,
            session.active_turn_no(),
            settings.speaker_similarity_threshold,
            action,
        )
        if payload is None:
            return

        logger.warning(
            "[Speaker] Mismatch detected: similarity=%.3f, threshold=%.3f, action=%s",
            similarity,
            settings.speaker_similarity_threshold,
            payload["action"],
        )
        if payload["action"] == "block" and not blocks_turn(payload["action"]):
            logger.warning("[Speaker] action=block is log-only in P3; turn continues")
        elif blocks_turn(payload["action"]):
            await session.cancel_current_turn()
        await session._emit("speaker_mismatch", payload, turn_no=payload["turn_no"])
    except Exception as exc:
        logger.error("[Speaker] Identity check failed: %s", exc)


async def _request_handoff(session: SessionRuntime, reason: str) -> None:
    """Record a staff handoff and mark the session as taken over."""
    import secrets

    from app.clock import now as clock_now

    excerpts = {
        "speaker_mismatch": "疑似换人，患者请求人工确认身份",
        "user_request": "患者请求转人工",
        "repeated_failure": "多次失败后请求转人工",
    }
    handoff_id = "HF" + "".join(str(secrets.randbelow(10)) for _ in range(6))
    await session._deps.repo.insert_handoff(
        handoff_id=handoff_id,
        session_id=session.state.session_id,
        reason=reason,
        transcript_excerpt=excerpts.get(reason, reason),
        created_at=clock_now().isoformat(),
    )
    session.set_human_takeover(True)
    await session._emit(
        "handoff_created",
        {"handoff_id": handoff_id, "reason": reason},
    )
    logger.info("[Speaker] Handoff %s reason=%s", handoff_id, reason)


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    sid: str | None = Query(None, description="Session ID for multi-client sharing"),
    patient: str | None = Query(
        None, description="Patient the client is signed in as (patient portal)"
    ),
    role: str | None = Query(None, description="monitor = read-only observer"),
):
    """WebSocket endpoint for voice desk sessions."""
    is_monitor = role == "monitor"
    await websocket.accept()

    outbox = Outbox(websocket)
    outbox.start()

    session: SessionRuntime | None = None
    hello_received = False
    rate_limiter = RateLimiter(max_per_sec=20)
    audio_buffer: list[bytes] = []
    is_recording = False
    audio_seq_reported_error = False
    last_barge_in_ts: float | None = None  # Track when last barge-in occurred

    async def send_error(code: str, message: str, retryable: bool = False):
        """Send error event."""
        await outbox.send_json({
            "type": "error",
            "id": f"err_{time.time_ns()}",
            "ts": int(time.time() * 1000),
            "turn_no": None,
            "payload": {
                "code": code,
                "message": message,
                "retryable": retryable,
            },
        })

    try:
        while True:
            message = await websocket.receive()

            # Client disconnected: leave cleanly. Without this check the
            # disconnect message falls through to `continue`, and the next
            # receive() raises WebSocketDisconnected — a spurious error
            # traceback on every normal disconnect.
            if message["type"] == "websocket.disconnect":
                logger.info("WebSocket disconnected by client")
                break

            # Handle binary frames (audio)
            if "bytes" in message:
                data = message["bytes"]

                try:
                    kind, flags, turn_no, seq, payload = unpack_frame(data)

                    if kind == KIND_CLIENT_AUDIO:
                        if is_recording:
                            audio_buffer.append(payload)

                            # Limit buffer size (30s at 16kHz = 1500 frames of 20ms)
                            if len(audio_buffer) > 1500:
                                await send_error(
                                    ErrorCode.AUDIO_TOO_LONG,
                                    "Audio exceeds 30 second limit",
                                )
                                audio_buffer.clear()
                                if session is not None:
                                    session.speaker_audio.clear()
                                is_recording = False
                            elif session is not None:
                                _queue_speaker_check(session, payload, flush=False)
                        elif not audio_seq_reported_error:
                            # Only report once per sequence
                            await send_error(
                                ErrorCode.NOT_RECORDING,
                                "Received audio frame without audio_start",
                            )
                            audio_seq_reported_error = True

                except ValueError as e:
                    logger.warning(f"Invalid frame: {e}")

                continue

            # Handle JSON messages
            if "text" not in message:
                continue

            text = message["text"]

            # Rate limit non-audio JSON messages
            if not rate_limiter.check():
                await send_error(ErrorCode.RATE_LIMITED, "Too many requests")
                continue

            # Parse envelope
            try:
                data = json.loads(text)
                envelope = Envelope.model_validate(data)
            except (json.JSONDecodeError, ValueError) as e:
                await send_error(ErrorCode.BAD_EVENT, f"Invalid message: {e}")
                continue

            event_type = envelope.type

            # Check if event type is known
            if event_type not in CLIENT_EVENTS:
                await send_error(
                    ErrorCode.UNKNOWN_EVENT_TYPE, f"Unknown event: {event_type}"
                )
                continue

            # Validate payload
            try:
                payload_model = PAYLOAD_MODELS.get(event_type)
                if payload_model:
                    payload = payload_model.model_validate(envelope.payload)
                else:
                    payload = envelope.payload
            except ValueError as e:
                await send_error(ErrorCode.BAD_EVENT, f"Invalid payload: {e}")
                continue

            # Handle hello (must be first message)
            if event_type == "hello":
                if hello_received:
                    await send_error(ErrorCode.BAD_EVENT, "Hello already received")
                    continue

                hello_received = True

                # Prioritize URL parameter for session_id
                requested_session_id = sid or payload.session_id

                if is_monitor:
                    target_sid = requested_session_id
                    if not target_sid:
                        await outbox.close()
                        await websocket.close(code=4404)
                        return

                    existing = _registry.get(target_sid) or _registry.get_detached(
                        target_sid
                    )
                    if not existing or existing.state.ended:
                        await outbox.close()
                        await websocket.close(code=4404)
                        return

                    session = existing
                    session.outbox.add_websocket(websocket, monitor=True)
                    deps = get_deps()

                    snapshot = await deps.session_repo.load_session(target_sid)
                    if session.state.ref is None and snapshot is not None:
                        session.state.ref = snapshot.ref

                    await outbox.send_json({
                        "type": "hello_ack",
                        "id": envelope.id,
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "session_id": target_sid,
                            "restored": True,
                            "server_version": "0.1.0",
                            "providers": {
                                "asr": "mock",
                                "llm": "mock",
                                "tts": "mock",
                                "memory": "mock",
                            },
                            "langgraph": settings.use_langgraph,
                            "capabilities": _hello_capability_flags(),
                            "vad_config": _vad_config(),
                            "session_ref": session.state.ref,
                        },
                    })

                    await _send_resume_views(
                        outbox,
                        session.state,
                        deps,
                        snapshot.messages if snapshot else [],
                    )
                    continue

                if patient and requested_session_id:
                    owner = await _session_owner(requested_session_id)
                    if owner and owner != patient:
                        logger.info(
                            "Patient %s refused session %s owned by %s; starting a new one",
                            patient,
                            requested_session_id,
                            owner,
                        )
                        requested_session_id = None

                # Check for session resume
                if requested_session_id:
                    # Still active (multi-client sharing via ?sid=) or detached
                    # by a page refresh: both attach to the live runtime. Without
                    # the active lookup, a second client rebuilt the session from
                    # the database and replaced the running one in the registry.
                    existing = _registry.get(requested_session_id) or _registry.get_detached(
                        requested_session_id
                    )
                    if existing and existing.state.ended:
                        existing = None
                    if existing:
                        # Resume from memory
                        session = existing
                        _registry.register(requested_session_id, session)

                        # Add this WebSocket to the session's outbox
                        session.outbox.add_websocket(websocket)

                        deps = get_deps()

                        # Replay state, patient, memory and conversation. The
                        # message log lives in the database, not on the runtime.
                        snapshot = await deps.session_repo.load_session(
                            requested_session_id
                        )
                        if session.state.ref is None and snapshot is not None:
                            session.state.ref = snapshot.ref

                        # hello_ack must be the first event this socket sees:
                        # patient views ride the shared session outbox (a
                        # second writer), so bind AFTER the ack to keep the
                        # ordering deterministic.
                        await outbox.send_json({
                            "type": "hello_ack",
                            "id": envelope.id,
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "session_id": requested_session_id,
                                "restored": True,
                                "server_version": "0.1.0",
                                "providers": {
                                    "asr": "mock",
                                    "llm": "mock",
                                    "tts": "mock",
                                    "memory": "mock",
                                },
                                "langgraph": settings.use_langgraph,
                                "capabilities": _hello_capability_flags(),
                                "vad_config": _vad_config(),
                                "session_ref": session.state.ref,
                            },
                        })

                        if patient and not session.state.patient_id:
                            if await bind_patient(session.state, deps, patient):
                                await _send_patient_views(session.outbox, session.state, deps)

                        logger.info(f"Session {requested_session_id} resumed from memory")

                        await _send_resume_views(
                            outbox,
                            session.state,
                            deps,
                            snapshot.messages if snapshot else [],
                        )

                        # NO greeting on resume
                        continue

                    # Try to restore from database
                    deps = get_deps()
                    snapshot = await deps.session_repo.load_session(requested_session_id)

                    if snapshot and snapshot.status == "ended":
                        snapshot = None

                    if snapshot:
                        # A broken restore must not close the socket: the client
                        # reconnects with the same session_id, so it would retry
                        # into the same failure forever. Fall through to a fresh
                        # session instead — only safe before hello_ack, after
                        # which the client is bound to this session_id.
                        restore_acked = False
                        try:
                            # Rebuild SessionRuntime from snapshot
                            logger.info(f"Session {requested_session_id} restored from database")

                            # Create session state
                            state = SessionState(
                                session_id=snapshot.session_id,
                                ref=snapshot.ref,
                                lang_mode=snapshot.lang_mode,
                                last_user_lang=snapshot.last_user_lang,
                            )

                            # Restore patient if present, otherwise fall back to
                            # the signed-in patient this client claims.
                            if snapshot.patient_id:
                                try:
                                    state.patient_id = snapshot.patient_id
                                    state.patient = await deps.profile_store.get_context(snapshot.patient_id)
                                except Exception as e:
                                    logger.warning(f"Failed to restore patient context: {e}")
                            elif patient:
                                await bind_patient(state, deps, patient)

                            # A pending card cannot survive a restart: the row
                            # holds the action's data but not its rendered view,
                            # and the ActionService slot is gone. Clear the row
                            # so it cannot block later resumes; the assistant
                            # re-proposes when the caller asks again.
                            state.pending = None
                            if snapshot.pending:
                                await deps.session_repo.update_session_pending(
                                    snapshot.session_id,
                                    None, None, None, None, None, None, None,
                                )

                            # Create SessionRuntime
                            from app.runtime.history import History, HistoryTurn
                            history = History()

                            # Restore recent conversation to history (group by turn_no)
                            turns_dict = {}
                            for msg in snapshot.messages[-20:]:
                                turn_no = msg["turn_no"]
                                if turn_no not in turns_dict:
                                    turns_dict[turn_no] = {"user": None, "assistant": []}

                                if msg["role"] == "user":
                                    turns_dict[turn_no]["user"] = msg
                                else:
                                    turns_dict[turn_no]["assistant"].append(msg)

                            # Build HistoryTurn objects
                            for turn_no in sorted(turns_dict.keys()):
                                turn_data = turns_dict[turn_no]
                                if turn_data["user"]:
                                    user_msg = turn_data["user"]
                                    assistant_text = " ".join(m["text"] for m in turn_data["assistant"])
                                    reply_lang = turn_data["assistant"][0].get("lang", "en") if turn_data["assistant"] else "en"

                                    history._turns.append(HistoryTurn(
                                        user_text=user_msg["text"],
                                        user_lang=user_msg.get("lang", "en"),
                                        assistant_text=assistant_text,
                                        reply_lang=reply_lang,
                                        interrupted=False,
                                    ))

                            session = SessionRuntime(state, outbox, deps, history)
                            # Continue numbering after the restored history. A fresh
                            # pipeline starts at 0, so the next turn would reuse
                            # turn_no 1 and every message of that turn would hit the
                            # (session_id, turn_no, seq) unique key and be dropped —
                            # the reply is visible live, then gone after a reload.
                            if snapshot.messages:
                                session.pipeline.turn_no = max(
                                    int(msg["turn_no"]) for msg in snapshot.messages
                                )
                            _registry.register(requested_session_id, session)

                            # Send hello_ack
                            await outbox.send_json({
                                "type": "hello_ack",
                                "id": envelope.id,
                                "ts": int(time.time() * 1000),
                                "turn_no": None,
                                "payload": {
                                    "session_id": requested_session_id,
                                    "restored": True,
                                    "server_version": "0.1.0",
                                    "providers": {
                                        "asr": deps.asr.provider_name if hasattr(deps.asr, "provider_name") else "mock",
                                        "llm": deps.llm.provider_name if hasattr(deps.llm, "provider_name") else "mock",
                                        "tts": deps.tts.provider_name if hasattr(deps.tts, "provider_name") else "mock",
                                        "memory": deps.soft_memory.backend_name if hasattr(deps.soft_memory, "backend_name") else "mock",
                                    },
                                    "langgraph": settings.use_langgraph,
                                    "capabilities": _hello_capability_flags(),
                                    "vad_config": _vad_config(),
                                    "session_ref": state.ref,
                                },
                            })
                            restore_acked = True

                            # Send state, patient, memory and conversation
                            await _send_resume_views(
                                outbox, state, deps, snapshot.messages
                            )

                            # NO greeting on resume
                            continue
                        except Exception:
                            if restore_acked:
                                raise
                            logger.exception(
                                "Failed to restore session %s from the database; "
                                "starting a new one",
                                requested_session_id,
                            )
                            session = None

                # New session
                session_id = generate_session_id()
                state = SessionState(session_id=session_id, lang_mode=payload.lang_mode)
                session = SessionRuntime(state, outbox)
                _registry.register(session_id, session)

                logger.info(f"New session {session_id} created")

                # Create session in database
                from app import clock

                deps = get_deps()
                state.ref = await deps.session_repo.create_session(
                    session_id, payload.lang_mode, clock.now().isoformat()
                )

                # Patient portal: the caller is already signed in, so load
                # their profile and memories before the first turn.
                if patient:
                    await bind_patient(state, deps, patient)

                # Send hello_ack with restored=false
                await outbox.send_json({
                    "type": "hello_ack",
                    "id": envelope.id,
                    "ts": int(time.time() * 1000),
                    "turn_no": None,
                    "payload": {
                        "session_id": session_id,
                        "restored": False,
                        "server_version": "0.1.0",
                        "providers": {
                            "asr": "mock",
                            "llm": "mock",
                            "tts": "mock",
                            "memory": "mock",
                        },
                        "langgraph": settings.use_langgraph,
                        "capabilities": _hello_capability_flags(),
                        "vad_config": _vad_config(),
                        "session_ref": state.ref,
                    },
                })

                # Send initial state
                await outbox.send_json({
                    "type": "state",
                    "id": f"state_{time.time_ns()}",
                    "ts": int(time.time() * 1000),
                    "turn_no": None,
                    "payload": {
                        "phase": "idle",
                        "lang_mode": state.lang_mode,
                        "reply_lang": state.last_user_lang,
                        "patient": _build_patient_view(state.patient),
                        "pending": None,
                        "voice_mode": state.voice_mode,
                    },
                })

                await _send_patient_views(outbox, state, deps)

                # Send greeting via system turn (placeholder - just send directly for now)
                await outbox.send_json({
                    "type": "assistant_sentence",
                    "id": f"greet_{time.time_ns()}",
                    "ts": int(time.time() * 1000),
                    "turn_no": 0,
                    "payload": {
                        "index": 0,
                        "display_text": "Hello! How can I help you today?",
                        "lang": "en",
                        "source_labels": [],
                        "sender_type": "ai",
                    },
                })

                # Persist the greeting: resume replays the conversation from
                # the database, so without this row the opener vanished on
                # every view switch / reconnect.
                from app import clock

                try:
                    await deps.session_repo.write_message(
                        session.state.session_id,
                        0,
                        1,
                        "assistant",
                        "Hello! How can I help you today?",
                        "en",
                        [],
                        clock.now().isoformat(),
                        sender_type="ai",
                    )
                except Exception as e:
                    logger.error(f"Failed to write greeting message: {e}", exc_info=True)

                continue

            # All other events require hello first
            if not hello_received or session is None:
                await send_error(ErrorCode.HELLO_REQUIRED, "Send hello first")
                continue

            if session.state.ended and event_type not in ("ping", "playback_done", "end_session"):
                await send_error(ErrorCode.SESSION_ENDED, "Session has ended")
                continue

            # Dispatch event. A single bad handler must not kill the whole
            # session loop (a payload field mismatch once dropped every
            # later turn), so isolate handler exceptions per message.
            try:
                if event_type == "set_lang_mode":
                    session.state.lang_mode = payload.lang_mode
                    await session.outbox.send_json({
                        "type": "state",
                        "id": f"state_{time.time_ns()}",
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "phase": "idle",
                            "lang_mode": session.state.lang_mode,
                            "reply_lang": None,
                            "patient": _build_patient_view(session.state.patient),
                            "pending": session.pending_view(),
                            "voice_mode": session.state.voice_mode,
                        },
                    })

                elif event_type == "set_voice_mode":
                    # Participant-only: monitors are read-only observers, and a
                    # remote flip could not open the patient's mic anyway
                    # (browser gesture requirement).
                    if is_monitor:
                        await send_error(
                            ErrorCode.BAD_EVENT, "Monitors cannot set voice mode"
                        )
                        continue
                    session.state.voice_mode = payload.mode
                    await session.outbox.send_json({
                        "type": "state",
                        "id": f"state_{time.time_ns()}",
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "phase": "idle",
                            "lang_mode": session.state.lang_mode,
                            "reply_lang": session.state.last_user_lang,
                            "patient": _build_patient_view(session.state.patient),
                            "pending": session.pending_view(),
                            "voice_mode": session.state.voice_mode,
                        },
                    })

                elif event_type == "end_session":
                    await session.end(payload.ended_by)

                elif event_type == "text_input":
                    if len(payload.text) > 500:
                        await send_error(ErrorCode.TEXT_TOO_LONG, "Text exceeds 500 chars")
                        continue

                    # Check if human has taken over
                    if session.state.human_takeover:
                        # Human mode: send message directly (no AI processing, just TTS)
                        await session.send_human_message(payload.text)
                    else:
                        # Normal mode: start AI turn
                        await session.start_turn(TextInput(text=payload.text))

                elif event_type == "audio_start":
                    # Streamline: the VAD also fires on noise and breath, so
                    # the in-flight turn is only cancelled once the clip's ASR
                    # proves it is speech (session.submit_audio). A real
                    # interruption during playback arrives as barge_in first.
                    if session.state.voice_mode == "streamline":
                        cancelled_turn = None
                    else:
                        cancelled_turn = await session.preempt_current_turn()
                    if cancelled_turn is not None:
                        await session.outbox.send_json({
                            "type": "turn_cancelled",
                            "id": envelope.id,
                            "ts": int(time.time() * 1000),
                            "turn_no": cancelled_turn,
                            "payload": {"turn_no": cancelled_turn},
                        })
                        # Mark this audio_start as following a barge-in
                        last_barge_in_ts = time.time()
                    audio_buffer.clear()
                    session.speaker_audio.clear()

                    # VAD mode: extract pre-roll audio from payload
                    session.state.ingress_timings = {"speech_start": time.time()}

                    if settings.continuous_mode and payload.pre_roll_b64:
                        import base64
                        pre_roll_bytes = base64.b64decode(payload.pre_roll_b64)
                        audio_buffer.append(pre_roll_bytes)
                        _queue_speaker_check(session, pre_roll_bytes, flush=False)

                    is_recording = True
                    audio_seq_reported_error = False

                elif event_type == "audio_end":
                    if is_recording:
                        # A clip shorter than ~300ms is an accidental tap —
                        # a single syllable needs more time. Skipping it
                        # prevents a stray click from cancelling the in-flight
                        # reply only to produce an empty "I didn't catch that"
                        # turn. Genuine attempts (>=300ms, even pure silence)
                        # still create a turn so push-to-talk feels alive.
                        pcm_data = b"".join(audio_buffer)
                        sample_count = len(pcm_data) // 2  # 16-bit PCM = 2 bytes per sample
                        duration_ms = (sample_count / 16000) * 1000 if sample_count > 0 else 0

                        if duration_ms < 300:
                            logger.info(
                                f"[WS] Skipping too-short audio "
                                f"(duration={duration_ms:.0f}ms, samples={sample_count}, "
                                f"post_barge_in={last_barge_in_ts is not None})"
                            )
                            audio_buffer.clear()
                            session.speaker_audio.clear()
                            is_recording = False
                            last_barge_in_ts = None
                            # Return to idle without creating a turn
                            continue

                        # Reset barge-in tracking after processing normal audio
                        after_barge_in = last_barge_in_ts is not None
                        last_barge_in_ts = None

                        session.state.ingress_timings["speech_end"] = time.time()
                        _queue_speaker_check(session, None, flush=True)
                        await session.submit_audio(pcm_data, after_barge_in=after_barge_in)

                    audio_buffer.clear()
                    is_recording = False

                elif event_type == "audio_cancel":
                    audio_buffer.clear()
                    session.speaker_audio.clear()
                    is_recording = False
                    last_barge_in_ts = None

                elif event_type == "barge_in":
                    # Tell the client to drop queued audio before awaiting
                    # cancellation. The turn's finally block can take the rest
                    # of the 300ms budget; playback must not wait for it.
                    barge_started = time.perf_counter()
                    last_barge_in_ts = time.time()
                    active = session.pipeline.active_turn
                    if active is not None:
                        active.timings["barge_in_detected"] = time.time()
                    await session.outbox.send_json({
                        "type": "clear_audio",
                        "id": f"{envelope.id}:clear",
                        "ts": int(time.time() * 1000),
                        "turn_no": payload.turn_no,
                        "payload": {},
                    })
                    server_ms = (time.perf_counter() - barge_started) * 1000
                    if active is not None:
                        active.timings["barge_in_stopped"] = time.time()
                        active.timings["barge_in_server_ms"] = server_ms
                    note_barge_in(server_ms)
                    logger.info(
                        "[Barge-in] Processed in %.0fms for turn %s",
                        server_ms,
                        payload.turn_no,
                    )
                    await session.cancel_current_turn()
                    await session.outbox.send_json({
                        "type": "turn_cancelled",
                        "id": envelope.id,
                        "ts": int(time.time() * 1000),
                        "turn_no": payload.turn_no,
                        "payload": {"turn_no": payload.turn_no},
                    })

                elif event_type == "action_confirm":
                    # Cancel current turn
                    await session.cancel_current_turn()

                    # Confirm action
                    deps = get_deps()
                    # Capture the pending action before confirm() executes it;
                    # its payload/view feed the result template vars.
                    pending = deps.action_service.get_pending(session.state.session_id)
                    reply_lang = (
                        session.state.requested_lang
                        or session.state.last_user_lang
                        or "yue"
                    )
                    try:
                        result = await deps.action_service.confirm(
                            session.state,
                            payload.action_id,
                            payload.version,
                            payload.payload_hash,
                        )
                    except DomainError as e:
                        logger.info(f"Action confirm rejected: {e.code}")
                        await session.outbox.send_json({
                            "type": "action_result",
                            "id": envelope.id,
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "action_id": payload.action_id,
                                "version": payload.version,
                                "kind": pending.kind if pending else None,
                                "ok": False,
                                "view": None,
                                "error_code": e.code,
                            },
                        })
                        await session.pipeline.run_system_turn(
                            ACTION_ERROR_TEMPLATES.get(e.code, "error_generic"),
                            {},
                            reply_lang,
                        )
                        continue
                    except Exception as e:
                        logger.exception(f"Action confirm failed: {e}")
                        await send_error("ACTION_FAILED", str(e))
                        continue

                    # Update session pending
                    session.state.pending = None

                    # Refresh cached profile after family/self updates so the
                    # UI and the next booking turn see the new family member.
                    if (
                        result.get("ok")
                        and session.state.patient_id
                        and result.get("kind") == "profile_update"
                    ):
                        try:
                            ctx = await deps.profile_store.get_context(
                                session.state.patient_id
                            )
                            if ctx:
                                session.state.patient = ctx
                            await _send_patient_views(session.outbox, session.state, deps)
                        except Exception:
                            logger.warning(
                                "Failed to refresh patient after profile confirm",
                                exc_info=True,
                            )

                    # Emit action_result (protocol shape: §6.2 ActionResultPayload)
                    await session.outbox.send_json({
                        "type": "action_result",
                        "id": envelope.id,
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "action_id": payload.action_id,
                            "version": payload.version,
                            "kind": result.get("kind"),
                            "ok": True,
                            "view": result.get("view"),
                            "error_code": None,
                        },
                    })

                    # Update state
                    await session.outbox.send_json({
                        "type": "state",
                        "id": f"state_{time.time_ns()}",
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "phase": "idle",
                            "lang_mode": session.state.lang_mode,
                            "reply_lang": session.state.last_user_lang,
                            "patient": _build_patient_view(session.state.patient),
                            "pending": None,
                            "voice_mode": session.state.voice_mode,
                        },
                    })

                    # Play result template via system turn (§12.2)
                    if pending is not None:
                        template_key, vars_dict = build_action_result_speech(
                            pending, reply_lang, deps.clinic_data or {}
                        )
                        await session.pipeline.run_system_turn(
                            template_key, vars_dict, reply_lang
                        )

                elif event_type == "action_cancel":
                    # Cancel current turn
                    await session.cancel_current_turn()

                    # Cancel action
                    deps = get_deps()
                    try:
                        await deps.action_service.cancel(
                            session.state,
                            payload.action_id,
                        )
                    except Exception as e:
                        logger.exception(f"Action cancel failed: {e}")
                        await send_error("ACTION_FAILED", str(e))
                        continue

                    # Update session pending
                    session.state.pending = None

                    # Emit action_updated
                    await session.outbox.send_json({
                        "type": "action_updated",
                        "id": envelope.id,
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "action_id": payload.action_id,
                            "status": "cancelled",
                        },
                    })

                    # Update state
                    await session.outbox.send_json({
                        "type": "state",
                        "id": f"state_{time.time_ns()}",
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "phase": "idle",
                            "lang_mode": session.state.lang_mode,
                            "reply_lang": session.state.last_user_lang,
                            "patient": _build_patient_view(session.state.patient),
                            "pending": None,
                            "voice_mode": session.state.voice_mode,
                        },
                    })

                    # Play the cancellation template via system turn (§12.2)
                    reply_lang = (
                        session.state.requested_lang
                        or session.state.last_user_lang
                        or "yue"
                    )
                    await session.pipeline.run_system_turn(
                        "action_cancelled_by_user", {}, reply_lang
                    )

                elif event_type == "memory_delete":
                    # Direct delete from the MemoryPanel. item_id uses the same
                    # scheme as the forget action (domain/actions.py):
                    # "all" | "profile:<field>" | "family:<member_id>" | "soft:<id>"
                    if not session.state.patient_id:
                        await send_error(ErrorCode.IDENTITY_REQUIRED, "Must be identified to delete memory")
                        continue

                    deps = get_deps()
                    patient_id = session.state.patient_id
                    repo = deps.profile_store.repo
                    try:
                        item_id = payload.item_id
                        if item_id == "all":
                            for mem in await deps.soft_memory.list(patient_id):
                                await deps.soft_memory.delete(patient_id, mem.item_id)
                            await repo.execute("DELETE FROM patients WHERE patient_id = ?", (patient_id,))
                            session.state.patient_id = None
                            session.state.patient = None
                        elif item_id.startswith("family:"):
                            member_id = item_id.split(":", 1)[1]
                            await repo.execute(
                                "DELETE FROM family_members WHERE member_id = ? AND patient_id = ?",
                                (member_id, patient_id),
                            )
                        elif item_id.startswith("profile:"):
                            # Whitelisted profile fields only (same as actions.py).
                            column = {
                                "name": "name_zh",
                                "preferred_call": "preferred_call",
                                "spelling_note": "spelling_note",
                            }.get(item_id.split(":", 1)[1])
                            if column:
                                await repo.execute(
                                    f"UPDATE patients SET {column} = NULL, updated_at = ? WHERE patient_id = ?",
                                    (datetime.now().isoformat(), patient_id),
                                )
                        elif item_id.startswith("soft:"):
                            await deps.soft_memory.delete(patient_id, item_id.split(":", 1)[1])
                        else:
                            await send_error(ErrorCode.BAD_EVENT, f"Unknown item_id: {item_id}")
                            continue

                        # Emit memory_updated with refreshed lists
                        if session.state.patient_id:
                            memories = await deps.soft_memory.list(session.state.patient_id)
                            patient = await deps.profile_store.get_context(session.state.patient_id)
                        else:
                            memories = []
                            patient = None

                        await session.outbox.send_json({
                            "type": "memory_updated",
                            "id": envelope.id,
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "items": [m.model_dump() for m in memories],
                                "profile": patient.model_dump() if patient else None,
                            },
                        })

                    except Exception as e:
                        logger.exception(f"Memory delete failed: {e}")
                        await send_error("MEMORY_DELETE_FAILED", str(e))

                elif event_type == "playback_done":
                    timings = session.pipeline._completed_turn_timings.get(
                        payload.turn_no
                    )
                    if timings is not None:
                        timings["audio_first_play"] = time.time()

                    # Client playback metrics (§13.6); wiring them into the
                    # trace comes with the trace-panel card.
                    logger.debug(
                        f"Playback done: turn={payload.turn_no}, "
                        f"first_audio_ms={payload.first_audio_ms}, "
                        f"interrupted={payload.interrupted}"
                    )

                elif event_type == "ping":
                    await outbox.send_json({
                        "type": "pong",
                        "id": envelope.id,
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {},
                    })

                elif event_type == "reset_speaker_profile":
                    session.speaker_audio.clear()
                    session.speaker_profile.reset()
                    logger.info("[Speaker] Profile reset by user request")

                elif event_type == "request_handoff":
                    await _request_handoff(session, payload.reason)

                elif event_type == "human_takeover":
                    session.set_human_takeover(payload.enabled)
                    logger.info(f"Human takeover: {'enabled' if payload.enabled else 'disabled'}")

            except Exception:
                logger.exception(f"Error handling {event_type}")
                await send_error(ErrorCode.INTERNAL, f"Failed to handle {event_type}")

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.exception(f"WebSocket error: {e}")
        # The socket is about to close; say why, or the client only sees a bare
        # close and retries blind.
        try:
            await send_error(
                ErrorCode.INTERNAL, "Session failed; please reconnect", retryable=True
            )
        except Exception:
            logger.debug("Could not report the WebSocket failure", exc_info=True)
    finally:
        # Remove this WebSocket from the outbox
        if session:
            session.outbox.remove_websocket(websocket)

            # Only detach if no more clients connected
            if session.outbox.participant_count() == 0:
                sid = session.state.session_id
                if session.state.ended:
                    await _registry.remove(sid)
                    logger.info(f"Session {sid} removed (ended, no clients)")
                else:
                    await _registry.detach(sid)
                    logger.info(f"Session {sid} detached (no clients)")


async def shutdown_registry():
    """Shutdown the session registry on app shutdown."""
    await _registry.shutdown()
