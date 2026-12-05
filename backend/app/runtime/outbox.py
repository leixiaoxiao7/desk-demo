"""Outbox: single writer for WebSocket messages.

Ensures ordered delivery of JSON events and binary audio frames.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import WebSocket

logger = logging.getLogger(__name__)


class Outbox:
    """Single writer for WebSocket messages (JSON and binary).

    All outbound messages for a session must go through this queue
    to maintain ordering and prevent concurrent writes.
    """

    def __init__(self, websocket: WebSocket):
        """Initialize the outbox.

        Args:
            websocket: The WebSocket connection to write to.
        """
        self._ws = websocket
        self._queue: asyncio.Queue[bytes | str] = asyncio.Queue()
        self._worker_task: asyncio.Task | None = None
        self._closed = False

    def start(self) -> None:
        """Start the worker task."""
        if self._worker_task is None:
            self._worker_task = asyncio.create_task(self._worker())

    async def send_json(self, data: dict) -> None:
        """Enqueue a JSON message."""
        if self._closed:
            return
        await self._queue.put(json.dumps(data, ensure_ascii=False))

    async def send_bytes(self, data: bytes) -> None:
        """Enqueue a binary message."""
        if self._closed:
            return
        await self._queue.put(data)

    async def _worker(self) -> None:
        """Worker loop: dequeue and send messages in order."""
        try:
            while not self._closed:
                try:
                    msg = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                try:
                    if isinstance(msg, bytes):
                        await self._ws.send_bytes(msg)
                    else:
                        await self._ws.send_text(msg)
                except Exception as e:
                    logger.error(f"Outbox send failed: {e}")
                    # Connection broken, stop sending
                    self._closed = True
                    break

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
