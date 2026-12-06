"""Session registry for managing WebSocket sessions.

Tracks active sessions, handles session resume, and manages session lifecycle.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.runtime.session import SessionRuntime

logger = logging.getLogger(__name__)


class SessionRegistry:
    """Registry for active WebSocket sessions with resume support."""

    def __init__(self, resume_timeout_s: int = 600):
        """Initialize the registry.

        Args:
            resume_timeout_s: Time in seconds to keep detached sessions for resume.
        """
        self._sessions: dict[str, SessionRuntime] = {}
        self._detached: dict[str, tuple[SessionRuntime, datetime]] = {}
        self._resume_timeout_s = resume_timeout_s
        self._cleanup_task: asyncio.Task | None = None

    def register(self, session_id: str, session: SessionRuntime) -> None:
        """Register a new active session."""
        # If session was detached, remove it from detached dict
        if session_id in self._detached:
            del self._detached[session_id]

        self._sessions[session_id] = session
        logger.info(f"Session {session_id} registered")

    def get(self, session_id: str) -> SessionRuntime | None:
        """Get an active session by ID."""
        return self._sessions.get(session_id)

    def live(self) -> list[tuple[SessionRuntime, bool]]:
        """Active sessions (False) plus detached sessions still inside the resume window (True).

        Ended sessions are excluded. Read-only: no detach/register/close side effects.
        """
        now = datetime.now(timezone.utc)
        result: list[tuple[SessionRuntime, bool]] = []
        for session in self._sessions.values():
            if getattr(session.state, "ended", False):
                continue
            result.append((session, False))
        for _sid, (session, detach_time) in list(self._detached.items()):
            if getattr(session.state, "ended", False):
                continue
            elapsed = (now - detach_time).total_seconds()
            if elapsed > self._resume_timeout_s:
                continue
            result.append((session, True))
        return result

    def get_detached(self, session_id: str) -> SessionRuntime | None:
        """Get a detached session if still within resume window."""
        if session_id not in self._detached:
            return None

        session, detach_time = self._detached[session_id]
        elapsed = (datetime.now(timezone.utc) - detach_time).total_seconds()

        if elapsed > self._resume_timeout_s:
            # Expired, clean it up
            logger.info(f"Session {session_id} expired after {elapsed:.1f}s")
            asyncio.create_task(self._close_session(session_id, session))
            return None

        return session

    async def detach(self, session_id: str) -> None:
        """Detach a session when WebSocket disconnects.

        Cancels current turn but keeps session in registry for potential resume.
        """
        session = self._sessions.pop(session_id, None)
        if not session:
            return

        logger.info(f"Session {session_id} detached")

        # Cancel current turn (don't close the session yet)
        await session.cancel_current_turn()

        # Move to detached state
        self._detached[session_id] = (session, datetime.now(timezone.utc))

        # Start cleanup task if not already running
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._cleanup_expired())

    async def remove(self, session_id: str) -> None:
        """Remove and close a session immediately."""
        session = self._sessions.pop(session_id, None)
        if session:
            await session.close()
            logger.info(f"Session {session_id} removed and closed")

    async def _close_session(self, session_id: str, session: SessionRuntime) -> None:
        """Close a session and clean up."""
        self._detached.pop(session_id, None)
        await session.close()
        logger.info(f"Session {session_id} closed")

    async def _cleanup_expired(self) -> None:
        """Periodically clean up expired detached sessions."""
        while self._detached:
            await asyncio.sleep(60)  # Check every minute

            now = datetime.now(timezone.utc)
            expired = []

            for session_id, (session, detach_time) in list(self._detached.items()):
                elapsed = (now - detach_time).total_seconds()
                if elapsed > self._resume_timeout_s:
                    expired.append((session_id, session))

            for session_id, session in expired:
                await self._close_session(session_id, session)

    async def shutdown(self) -> None:
        """Shutdown all sessions."""
        # Cancel cleanup task
        if self._cleanup_task and not self._cleanup_task.done():
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass

        # Close all active sessions
        for session_id, session in list(self._sessions.items()):
            await session.close()

        # Close all detached sessions
        for session_id, (session, _) in list(self._detached.items()):
            await session.close()

        self._sessions.clear()
        self._detached.clear()
        logger.info("SessionRegistry shutdown complete")
