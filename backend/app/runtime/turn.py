"""Turn pipeline - placeholder implementation for T05.

This is a minimal echo implementation. Full implementation in T16.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.runtime.session import SessionState

logger = logging.getLogger(__name__)

# Stand-in for LLM/ASR latency. Integration tests set this > 0 so barge-in can cancel
# before assistant_sentence (see tests/integration/test_barge_in_cancels.py).
PLACEHOLDER_DELAY_S = 0.0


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


class TurnPipeline:
    """Placeholder turn pipeline that echoes user text.

    Full implementation in T16 will include:
    - ASR, normalization, language detection
    - Safety guard
    - LangGraph agent execution
    - SpeechOutput with TTS
    - History commit
    - Background memory write
    """

    def __init__(self, session_state: SessionState, emit_fn):
        """Initialize the turn pipeline.

        Args:
            session_state: Current session state.
            emit_fn: Async function to emit events: emit_fn(event_type, payload).
        """
        self.session = session_state
        self.emit = emit_fn
        self.turn_no = 0

    async def run(self, inp: TextInput | AudioInput) -> None:
        """Run one turn - placeholder that echoes user text.

        Args:
            inp: User input (text or audio).
        """
        self.turn_no += 1
        turn_id = f"turn_{uuid.uuid4().hex[:12]}"

        try:
            # Update state to thinking
            await self.emit("state", {
                "phase": "thinking",
                "lang_mode": self.session.lang_mode,
                "reply_lang": "en",
                "patient": None,
                "pending": None,
            })

            if PLACEHOLDER_DELAY_S > 0:
                await asyncio.sleep(PLACEHOLDER_DELAY_S)

            # For audio, would do ASR here (T16)
            if isinstance(inp, AudioInput):
                # Placeholder: just say we got audio
                user_text = "[Audio received - ASR not implemented yet]"
                await self.emit("transcript_final", {"text": user_text, "lang": "en"})
            else:
                user_text = inp.text

            # Echo the user's text as assistant response
            assistant_text = f"You said: {user_text}"

            await self.emit("assistant_sentence", {
                "index": 0,
                "display_text": assistant_text,
                "lang": "en",
                "source_labels": [],
            })

            # Send turn summary
            await self.emit("turn_summary", {
                "summary": {
                    "turn_no": self.turn_no,
                    "turn_id": turn_id,
                    "skill": None,
                    "route_method": None,
                    "metrics": {},
                    "tokens": {},
                    "cost_usd_est": None,
                    "flags": [],
                    "error_code": None,
                }
            })

            # Update state back to idle
            await self.emit("state", {
                "phase": "idle",
                "lang_mode": self.session.lang_mode,
                "reply_lang": "en",
                "patient": None,
                "pending": None,
            })

        except asyncio.CancelledError:
            logger.info(f"Turn {self.turn_no} cancelled")
            raise
        except Exception as e:
            logger.exception(f"Turn {self.turn_no} error: {e}")
            # Send error event
            await self.emit("error", {
                "code": "INTERNAL",
                "message": str(e),
                "retryable": False,
                "turn_no": self.turn_no,
            })
