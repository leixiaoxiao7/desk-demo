"""Outbox: single writer for WebSocket messages.

Ensures ordered delivery of JSON events and binary audio frames.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import WebSocket

logger = logging.getLogger(__name__)


class Outbox:
    """Multi-client writer for WebSocket messages (JSON and binary).

    All outbound messages for a session must go through this queue
    to maintain ordering and prevent concurrent writes. Supports
    broadcasting to multiple WebSocket connections for the same session.
    """

    def __init__(self, websocket: WebSocket | None = None):
        """Initialize the outbox.

        Args:
            websocket: Initial WebSocket connection (optional for multi-client mode).
        """
        self._websockets: list[WebSocket] = [websocket] if websocket else []
        self._monitors: set[WebSocket] = set()
        self._queue: asyncio.Queue[bytes | str] = asyncio.Queue()
        self._worker_task: asyncio.Task | None = None
        self._closed = False
        self.last_activity_ms = int(time.time() * 1000)

    def add_websocket(self, ws: WebSocket, *, monitor: bool = False) -> None:
        """Add a WebSocket client to this outbox."""
        if ws not in self._websockets:
            self._websockets.append(ws)
            logger.info(f"Added WebSocket to outbox (total: {len(self._websockets)})")
        if monitor:
            self._monitors.add(ws)

    def remove_websocket(self, ws: WebSocket) -> None:
        """Remove a WebSocket client from this outbox."""
        self._monitors.discard(ws)
        if ws in self._websockets:
            self._websockets.remove(ws)
            logger.info(f"Removed WebSocket from outbox (remaining: {len(self._websockets)})")

    def participant_count(self) -> int:
        """Connected sockets that are not read-only monitors."""
        return len(self._websockets) - len(self._monitors)

    def monitor_count(self) -> int:
        return len(self._monitors)

    def start(self) -> None:
        """Start the worker task."""
        if self._worker_task is None:
            self._worker_task = asyncio.create_task(self._worker())

    async def send_json(self, data: dict) -> None:
        """Enqueue a JSON message."""
        if self._closed:
            return
        self.last_activity_ms = int(time.time() * 1000)
        await self._queue.put(json.dumps(data, ensure_ascii=False))

    async def send_bytes(self, data: bytes) -> None:
        """Enqueue a binary message."""
        if self._closed:
            return
        await self._queue.put(data)

    async def _worker(self) -> None:
        """Worker loop: dequeue and broadcast messages to all clients."""
        try:
            while not self._closed:
                try:
                    msg = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                dead_sockets = []
                for ws in self._websockets:
                    try:
                        # 2026-12-06 amendment to plan2 contract (d): monitors
                        # receive TTS binary frames too, so the reception tab
                        # can play the selected session's audio.
                        if isinstance(msg, bytes):
                            await ws.send_bytes(msg)
                        else:
                            await ws.send_text(msg)
                    except Exception as e:
                        logger.error(f"Failed to send to WebSocket: {e}")
                        dead_sockets.append(ws)

                # Clean up dead connections
                for ws in dead_sockets:
                    self.remove_websocket(ws)

        except asyncio.CancelledError:
            logger.debug("Outbox worker cancelled")
        except Exception as e:
            logger.exception(f"Outbox worker error: {e}")

    async def close(self) -> None:
        """Close the outbox and stop the worker."""
        self._closed = True

        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
