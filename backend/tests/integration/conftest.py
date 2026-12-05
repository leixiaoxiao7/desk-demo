"""Shared helpers for WebSocket integration tests.

The T16 turn pipeline interleaves JSON events with binary TTS audio
frames (MockTTS kind=2). Starlette's WebSocketTestSession.receive_json()
cannot handle those: it raises KeyError on binary frames, and it has no
timeout parameter (passing one raises TypeError). These helpers receive
raw frames, skip binary audio, and parse JSON events.
"""
from __future__ import annotations

import json

from starlette.websockets import WebSocketDisconnect

# Frame budget: safety net so a broken pipeline fails the test instead of
# blocking forever.
MAX_FRAMES = 200


def recv_json(ws):
    """Receive the next JSON event, skipping binary TTS audio frames."""
    for _ in range(MAX_FRAMES):
        message = ws.receive()
        if message.get("type") == "websocket.close":
            raise WebSocketDisconnect(message.get("code", 1000))
        if "text" in message:
            return json.loads(message["text"])
        # Binary audio frame from the TTS worker: skip it.
    raise AssertionError("No JSON event arrived within the frame budget")


def recv_until(ws, event_type):
    """Receive events until ``event_type`` arrives.

    Returns (target_event, all_events_seen). Binary frames are skipped.
    """
    seen: list[dict] = []
    for _ in range(MAX_FRAMES):
        msg = recv_json(ws)
        seen.append(msg)
        if msg["type"] == event_type:
            return msg, seen
    raise AssertionError(f"'{event_type}' did not arrive within the frame budget")