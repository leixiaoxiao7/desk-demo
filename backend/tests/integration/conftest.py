"""Shared helpers for WebSocket integration tests.

The T16 turn pipeline interleaves JSON events with binary TTS audio
frames (MockTTS kind=2). Starlette's WebSocketTestSession.receive_json()
cannot handle those: it raises KeyError on binary frames, and it has no
timeout parameter (passing one raises TypeError). These helpers receive
raw frames, skip binary audio, and parse JSON events.

``ws.receive()`` blocks forever when the server legitimately decides to
send nothing (for example a clip below the 300 ms accidental-tap guard in
``ws.py``). A blocking call with no wall-clock guard turns "server stayed
silent" into "pytest hangs", which is worse than a plain failure. Every
receive therefore goes through a bounded wait.
"""
from __future__ import annotations

import json
import threading

from starlette.websockets import WebSocketDisconnect

# Frame budget: safety net so a broken pipeline fails the test instead of
# blocking forever.
MAX_FRAMES = 200

# Wall-clock ceiling for a single frame. Generous on purpose: real providers
# are mocked in these tests, so a well-behaved turn answers in milliseconds.
RECV_TIMEOUT_S = 20.0


def _recv_bounded(ws, timeout: float = RECV_TIMEOUT_S):
    """``ws.receive()`` with a wall-clock ceiling.

    Starlette's test session has no timeout parameter, so the blocking call
    runs on a daemon thread and the caller waits on it with a deadline.
    """
    box: dict[str, object] = {}

    def _pull() -> None:
        try:
            box["message"] = ws.receive()
        except BaseException as exc:  # re-raised on the caller's thread
            box["error"] = exc

    worker = threading.Thread(target=_pull, daemon=True)
    worker.start()
    worker.join(timeout)

    if worker.is_alive():
        raise AssertionError(
            f"No frame arrived within {timeout:.0f}s. The server accepted the "
            f"input but never produced an event — check the input itself "
            f"(e.g. a clip shorter than the 300 ms accidental-tap guard in "
            f"ws.py produces no turn at all)."
        )
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box["message"]


def recv_json(ws, timeout: float = RECV_TIMEOUT_S):
    """Receive the next JSON event, skipping binary TTS audio frames."""
    for _ in range(MAX_FRAMES):
        message = _recv_bounded(ws, timeout)
        if message.get("type") == "websocket.close":
            raise WebSocketDisconnect(message.get("code", 1000))
        if "text" in message:
            return json.loads(message["text"])
        # Binary audio frame from the TTS worker: skip it.
    raise AssertionError("No JSON event arrived within the frame budget")


def recv_until(ws, event_type, timeout: float = RECV_TIMEOUT_S):
    """Receive events until ``event_type`` arrives.

    Returns (target_event, all_events_seen). Binary frames are skipped.
    """
    seen: list[dict] = []
    for _ in range(MAX_FRAMES):
        msg = recv_json(ws, timeout)
        seen.append(msg)
        if msg["type"] == event_type:
            return msg, seen
    raise AssertionError(f"'{event_type}' did not arrive within the frame budget")