"""WebSocket endpoint for real-time voice desk interaction."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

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
async def websocket_endpoint(websocket: WebSocket):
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

                # Check for session resume
                requested_session_id = payload.session_id
                if requested_session_id:
                    existing = _registry.get_detached(requested_session_id)
                    if existing:
                        # Resume session
                        session = existing
                        _registry.register(requested_session_id, session)
                        session.outbox = outbox  # Update outbox to new connection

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

            # Dispatch event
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

            elif event_type == "ping":
                await outbox.send_json({
                    "type": "pong",
                    "id": envelope.id,
                    "ts": int(time.time() * 1000),
                    "turn_no": None,
                    "payload": {},
                })

            # Other events (action_confirm, action_cancel, memory_delete, playback_done)
            # are handled in T10, T12, T16

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.exception(f"WebSocket error: {e}")
    finally:
        # Detach session (keep it for resume)
        if session:
            await _registry.detach(session.state.session_id)


async def shutdown_registry():
    """Shutdown the session registry on app shutdown."""
    await _registry.shutdown()
