"""WebSocket endpoint for real-time voice desk interaction."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, status

from app.config import settings
from app.deps import get_deps
from app.protocol.errors import ErrorCode
from app.protocol.events import CLIENT_EVENTS, PAYLOAD_MODELS, Envelope
from app.protocol.frames import KIND_CLIENT_AUDIO, unpack_frame
from app.runtime.outbox import Outbox
from app.runtime.registry import SessionRegistry
from app.runtime.session import (
    SessionRuntime,
    SessionState,
    TextInput,
    generate_session_id,
)
from app.runtime.turn import AudioInput

logger = logging.getLogger(__name__)

router = APIRouter()

# Global session registry
_registry = SessionRegistry(resume_timeout_s=settings.session_resume_s)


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


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    sid: str | None = Query(None, description="Session ID for multi-client sharing")
):
    """WebSocket endpoint for voice desk sessions."""
    await websocket.accept()

    outbox = Outbox(websocket)
    outbox.start()

    session: SessionRuntime | None = None
    hello_received = False
    rate_limiter = RateLimiter(max_per_sec=20)
    audio_buffer: list[bytes] = []
    is_recording = False
    audio_seq_reported_error = False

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
                                is_recording = False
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

                # Check for session resume
                if requested_session_id:
                    existing = _registry.get_detached(requested_session_id)
                    if existing:
                        # Resume session
                        session = existing
                        _registry.register(requested_session_id, session)

                        # Add this WebSocket to the session's outbox
                        session.outbox.add_websocket(websocket)

                        logger.info(f"Session {requested_session_id} resumed")

                        # Send hello_ack with restored=true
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
                                "capabilities": {
                                    "barge_in_vad": settings.enable_barge_in_vad,
                                },
                            },
                        })

                        # Send state
                        await outbox.send_json({
                            "type": "state",
                            "id": f"state_{time.time_ns()}",
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "phase": "idle",
                                "lang_mode": session.state.lang_mode,
                                "reply_lang": None,
                                "patient": None,
                                "pending": None,
                            },
                        })

                        # Send memory_updated (empty for now)
                        await outbox.send_json({
                            "type": "memory_updated",
                            "id": f"mem_{time.time_ns()}",
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {"items": [], "profile": None},
                        })

                        # NO greeting on resume
                        continue

                # New session
                session_id = generate_session_id()
                state = SessionState(session_id=session_id, lang_mode=payload.lang_mode)
                session = SessionRuntime(state, outbox)
                _registry.register(session_id, session)

                logger.info(f"New session {session_id} created")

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
                        "capabilities": {
                            "barge_in_vad": settings.enable_barge_in_vad,
                        },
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
                        "reply_lang": None,
                        "patient": None,
                        "pending": None,
                    },
                })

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
                    },
                })

                continue

            # All other events require hello first
            if not hello_received or session is None:
                await send_error(ErrorCode.HELLO_REQUIRED, "Send hello first")
                continue

            # Dispatch event. A single bad handler must not kill the whole
            # session loop (a payload field mismatch once dropped every
            # later turn), so isolate handler exceptions per message.
            try:
                if event_type == "set_lang_mode":
                    session.state.lang_mode = payload.lang_mode
                    await outbox.send_json({
                        "type": "state",
                        "id": f"state_{time.time_ns()}",
                        "ts": int(time.time() * 1000),
                        "turn_no": None,
                        "payload": {
                            "phase": "idle",
                            "lang_mode": session.state.lang_mode,
                            "reply_lang": None,
                            "patient": None,
                            "pending": None,
                        },
                    })

                elif event_type == "text_input":
                    if len(payload.text) > 500:
                        await send_error(ErrorCode.TEXT_TOO_LONG, "Text exceeds 500 chars")
                        continue

                    await session.start_turn(TextInput(text=payload.text))

                elif event_type == "audio_start":
                    cancelled_turn = session.active_turn_no()
                    await session.cancel_current_turn()
                    if cancelled_turn is not None:
                        await outbox.send_json({
                            "type": "turn_cancelled",
                            "id": envelope.id,
                            "ts": int(time.time() * 1000),
                            "turn_no": cancelled_turn,
                            "payload": {"turn_no": cancelled_turn},
                        })
                    audio_buffer.clear()

                    # VAD mode: extract pre-roll audio from payload
                    if settings.enable_barge_in_vad and payload.pre_roll_b64:
                        import base64
                        pre_roll_bytes = base64.b64decode(payload.pre_roll_b64)
                        audio_buffer.append(pre_roll_bytes)

                    is_recording = True
                    audio_seq_reported_error = False

                elif event_type == "audio_end":
                    if is_recording:
                        # Convert PCM frames to WAV. An empty buffer is still a turn
                        # (silence); skipping it made push-to-talk look dead.
                        import wave
                        import io

                        pcm_data = b"".join(audio_buffer)
                        wav_io = io.BytesIO()
                        with wave.open(wav_io, "wb") as wav:
                            wav.setnchannels(1)
                            wav.setsampwidth(2)  # 16-bit
                            wav.setframerate(16000)
                            wav.writeframes(pcm_data)

                        wav_bytes = wav_io.getvalue()
                        await session.start_turn(AudioInput(wav=wav_bytes))

                    audio_buffer.clear()
                    is_recording = False

                elif event_type == "audio_cancel":
                    audio_buffer.clear()
                    is_recording = False

                elif event_type == "barge_in":
                    await session.cancel_current_turn()
                    await outbox.send_json({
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
                    try:
                        result = await deps.action_service.confirm(
                            session_id=session.state.session_id,
                            action_id=payload.action_id,
                        )

                        # Update session pending
                        session.state.pending = None

                        # Emit action_result
                        await outbox.send_json({
                            "type": "action_result",
                            "id": envelope.id,
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "action_id": payload.action_id,
                                "ok": True,
                                "result": result,
                            },
                        })

                        # Update state
                        await outbox.send_json({
                            "type": "state",
                            "id": f"state_{time.time_ns()}",
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "phase": "idle",
                                "lang_mode": session.state.lang_mode,
                                "reply_lang": None,
                                "patient": session.state.patient.model_dump() if session.state.patient else None,
                                "pending": None,
                            },
                        })

                        # Play result template via system turn (simplified)
                        # Full implementation would use TurnPipeline.run_system_turn

                    except Exception as e:
                        logger.exception(f"Action confirm failed: {e}")
                        await send_error("ACTION_FAILED", str(e))

                elif event_type == "action_cancel":
                    # Cancel current turn
                    await session.cancel_current_turn()

                    # Cancel action
                    deps = get_deps()
                    try:
                        await deps.action_service.cancel(
                            session_id=session.state.session_id,
                            action_id=payload.action_id,
                        )

                        # Update session pending
                        session.state.pending = None

                        # Emit action_updated
                        await outbox.send_json({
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
                        await outbox.send_json({
                            "type": "state",
                            "id": f"state_{time.time_ns()}",
                            "ts": int(time.time() * 1000),
                            "turn_no": None,
                            "payload": {
                                "phase": "idle",
                                "lang_mode": session.state.lang_mode,
                                "reply_lang": None,
                                "patient": session.state.patient.model_dump() if session.state.patient else None,
                                "pending": None,
                            },
                        })

                    except Exception as e:
                        logger.exception(f"Action cancel failed: {e}")
                        await send_error("ACTION_FAILED", str(e))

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

                        await outbox.send_json({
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

            except Exception:
                logger.exception(f"Error handling {event_type}")
                await send_error(ErrorCode.INTERNAL, f"Failed to handle {event_type}")

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.exception(f"WebSocket error: {e}")
    finally:
        # Remove this WebSocket from the outbox
        if session:
            session.outbox.remove_websocket(websocket)

            # Only detach if no more clients connected
            if len(session.outbox._websockets) == 0:
                await _registry.detach(session.state.session_id)
                logger.info(f"Session {session.state.session_id} detached (no clients)")


async def shutdown_registry():
    """Shutdown the session registry on app shutdown."""
    await _registry.shutdown()
