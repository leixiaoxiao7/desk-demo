"""Repository for session persistence (conversations, events, state)."""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.domain.repo import Repository

logger = logging.getLogger(__name__)


def generate_session_ref() -> str:
    """Human-readable call reference (会话编号), e.g. C042517."""
    return f"C{secrets.randbelow(1_000_000):06d}"


class SessionSnapshot:
    """Complete session state loaded from database."""

    def __init__(
        self,
        session_id: str,
        patient_id: str | None,
        status: str,
        lang_mode: str,
        last_user_lang: str | None,
        last_reply_lang: str | None,
        pending: dict[str, Any] | None,  # {action_id, version, kind, status, payload, payload_hash, expires_at}
        started_at: str,
        last_turn_at: str | None,
        ended_at: str | None,
        staff_note: str | None,
        tags: list[str],
        messages: list[dict[str, Any]],  # [{message_id, turn_no, seq, role, text, lang, source_labels, created_at}]
        ref: str | None = None,
    ):
        self.session_id = session_id
        self.ref = ref
        self.patient_id = patient_id
        self.status = status
        self.lang_mode = lang_mode
        self.last_user_lang = last_user_lang
        self.last_reply_lang = last_reply_lang
        self.pending = pending
        self.started_at = started_at
        self.last_turn_at = last_turn_at
        self.ended_at = ended_at
        self.staff_note = staff_note
        self.tags = tags
        self.messages = messages


class SessionRepo:
    """Repository for session-related operations."""

    def __init__(self, repo: Repository):
        self.repo = repo

    async def create_session(self, session_id: str, lang_mode: str, started_at: str) -> str | None:
        """Create a new session record with its human-readable ref.

        Args:
            session_id: Unique session identifier
            lang_mode: Language mode (auto/yue/en/zh)
            started_at: ISO8601 timestamp

        Returns:
            The session's ref (会话编号), or None if the insert failed.
        """
        ref = generate_session_ref()
        for _attempt in range(5):
            try:
                await self.repo.execute(
                    """
                    INSERT INTO sessions (session_id, lang_mode, started_at, created_at, updated_at, ref)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, lang_mode, started_at, started_at, started_at, ref),
                )
                return ref
            except sqlite3.IntegrityError:
                ref = generate_session_ref()  # Ref collision, retry
                continue
            except Exception as e:
                logger.error(f"Failed to create session {session_id}: {e}", exc_info=True)
                return None
        logger.error(f"Failed to create session {session_id}: ref collisions")
        return None

    async def update_session_patient(self, session_id: str, patient_id: str | None) -> None:
        """Update session's patient_id.

        Args:
            session_id: Session identifier
            patient_id: Patient identifier or None
        """
        try:
            await self.repo.execute(
                "UPDATE sessions SET patient_id = ?, updated_at = ? WHERE session_id = ?",
                (patient_id, datetime.now(timezone.utc).isoformat(), session_id),
            )
        except Exception as e:
            logger.error(f"Failed to update session patient {session_id}: {e}", exc_info=True)

    async def update_session_pending(
        self,
        session_id: str,
        action_id: str | None,
        version: int | None,
        kind: str | None,
        status: str | None,
        payload_json: str | None,
        payload_hash: str | None,
        expires_at: str | None,
    ) -> None:
        """Update session's pending action fields.

        Args:
            session_id: Session identifier
            action_id: Action ID or None to clear
            version: Action version
            kind: Action kind
            status: Action status
            payload_json: JSON-encoded payload
            payload_hash: Payload hash
            expires_at: ISO8601 expiry timestamp
        """
        try:
            await self.repo.execute(
                """
                UPDATE sessions
                SET pending_action_id = ?, pending_version = ?, pending_kind = ?,
                    pending_status = ?, pending_payload_json = ?, pending_payload_hash = ?,
                    pending_expires_at = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (
                    action_id,
                    version,
                    kind,
                    status,
                    payload_json,
                    payload_hash,
                    expires_at,
                    datetime.now(timezone.utc).isoformat(),
                    session_id,
                ),
            )
        except Exception as e:
            logger.error(f"Failed to update session pending {session_id}: {e}", exc_info=True)

    async def update_session_status(
        self, session_id: str, status: str, ended_at: str | None = None
    ) -> None:
        """Update session status and optionally ended_at.

        Args:
            session_id: Session identifier
            status: New status (active/ended/handoff)
            ended_at: ISO8601 timestamp when session ended
        """
        try:
            await self.repo.execute(
                "UPDATE sessions SET status = ?, ended_at = ?, updated_at = ? WHERE session_id = ?",
                (status, ended_at, datetime.now(timezone.utc).isoformat(), session_id),
            )
        except Exception as e:
            logger.error(f"Failed to update session status {session_id}: {e}", exc_info=True)

    async def update_session_last_turn(self, session_id: str, last_turn_at: str) -> None:
        """Update session's last_turn_at timestamp.

        Args:
            session_id: Session identifier
            last_turn_at: ISO8601 timestamp of last turn
        """
        try:
            await self.repo.execute(
                "UPDATE sessions SET last_turn_at = ?, updated_at = ? WHERE session_id = ?",
                (last_turn_at, datetime.now(timezone.utc).isoformat(), session_id),
            )
        except Exception as e:
            logger.error(f"Failed to update session last_turn {session_id}: {e}", exc_info=True)

    async def update_session_langs(
        self, session_id: str, last_user_lang: str | None, last_reply_lang: str | None
    ) -> None:
        """Update session's last detected languages.

        Args:
            session_id: Session identifier
            last_user_lang: Last detected user language
            last_reply_lang: Last reply language
        """
        try:
            await self.repo.execute(
                """
                UPDATE sessions SET last_user_lang = ?, last_reply_lang = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (last_user_lang, last_reply_lang, datetime.now(timezone.utc).isoformat(), session_id),
            )
        except Exception as e:
            logger.error(f"Failed to update session langs {session_id}: {e}", exc_info=True)

    async def update_session_staff(
        self, session_id: str, staff_note: str | None, tags: list[str] | None
    ) -> None:
        """Update session's staff note and tags (staff modifications).

        Args:
            session_id: Session identifier
            staff_note: Staff note text
            tags: List of tag strings
        """
        try:
            tags_json = json.dumps(tags if tags is not None else [], ensure_ascii=False)
            await self.repo.execute(
                "UPDATE sessions SET staff_note = ?, tags = ?, updated_at = ? WHERE session_id = ?",
                (staff_note, tags_json, datetime.now(timezone.utc).isoformat(), session_id),
            )
        except Exception as e:
            logger.error(f"Failed to update session staff fields {session_id}: {e}", exc_info=True)

    async def write_message(
        self,
        session_id: str,
        turn_no: int,
        seq: int,
        role: str,
        text: str,
        lang: str | None,
        source_labels: list[str] | None,
        created_at: str,
        sender_type: str = "ai",
    ) -> None:
        """Write a conversation message.

        Args:
            session_id: Session identifier
            turn_no: Turn number
            seq: Sequence number within turn (0 for user, 0+ for assistant)
            role: 'user' or 'assistant'
            text: Message text
            lang: Language code (yue/en/zh)
            source_labels: List of source labels (e.g., ['M1', 'KB2'])
            created_at: ISO8601 timestamp
            sender_type: 'ai' or 'human' (a receptionist reply during takeover)
        """
        try:
            message_id = f"{session_id}_{turn_no}_{seq}"
            source_labels_json = json.dumps(source_labels or [], ensure_ascii=False)
            await self.repo.execute(
                """
                INSERT INTO messages (message_id, session_id, turn_no, seq, role, text, lang, source_labels, sender_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (message_id, session_id, turn_no, seq, role, text, lang, source_labels_json, sender_type, created_at),
            )
        except Exception as e:
            logger.error(
                f"Failed to write message {session_id} turn {turn_no} seq {seq}: {e}", exc_info=True
            )

    async def write_event(
        self,
        session_id: str,
        turn_no: int | None,
        event_type: str,
        payload: dict[str, Any],
        created_at: str,
    ) -> None:
        """Write a session event.

        Args:
            session_id: Session identifier
            turn_no: Turn number or None for session-level events
            event_type: Event type (patient_identified/action_proposed/action_result/handoff_created/memory_updated)
            payload: Event payload dict
            created_at: ISO8601 timestamp
        """
        try:
            # Generate event_id from timestamp and type
            import uuid

            event_id = f"{session_id}_{event_type}_{uuid.uuid4().hex[:8]}"
            payload_json = json.dumps(payload, ensure_ascii=False)
            await self.repo.execute(
                """
                INSERT INTO session_events (event_id, session_id, turn_no, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (event_id, session_id, turn_no, event_type, payload_json, created_at),
            )
        except Exception as e:
            logger.error(f"Failed to write event {event_type} for {session_id}: {e}", exc_info=True)

    async def load_session(self, session_id: str) -> SessionSnapshot | None:
        """Load complete session state from database.

        Args:
            session_id: Session identifier

        Returns:
            SessionSnapshot or None if not found
        """
        try:
            # Load session record
            session_row = await self.repo.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,), fetch_one=True
            )
            if not session_row:
                return None

            # Load messages
            messages = await self.repo.execute(
                """
                SELECT message_id, turn_no, seq, role, text, lang, source_labels, sender_type, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY turn_no, seq
                """,
                (session_id,),
                fetch_all=True,
            )

            # Parse pending action if present
            pending = None
            if session_row["pending_action_id"]:
                pending = {
                    "action_id": session_row["pending_action_id"],
                    "version": session_row["pending_version"],
                    "kind": session_row["pending_kind"],
                    "status": session_row["pending_status"],
                    "payload": json.loads(session_row["pending_payload_json"]),
                    "payload_hash": session_row["pending_payload_hash"],
                    "expires_at": session_row["pending_expires_at"],
                }

            # Parse tags
            tags = json.loads(session_row["tags"])

            # Parse source_labels in messages
            for msg in messages:
                if msg["source_labels"]:
                    msg["source_labels"] = json.loads(msg["source_labels"])

            return SessionSnapshot(
                session_id=session_row["session_id"],
                ref=session_row["ref"] if "ref" in session_row.keys() else None,
                patient_id=session_row["patient_id"],
                status=session_row["status"],
                lang_mode=session_row["lang_mode"],
                last_user_lang=session_row["last_user_lang"],
                last_reply_lang=session_row["last_reply_lang"],
                pending=pending,
                started_at=session_row["started_at"],
                last_turn_at=session_row["last_turn_at"],
                ended_at=session_row["ended_at"],
                staff_note=session_row["staff_note"],
                tags=tags,
                messages=messages,
            )
        except Exception as e:
            logger.error(f"Failed to load session {session_id}: {e}", exc_info=True)
            return None

    async def list_sessions(
        self, status: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[dict[str, Any]]:
        """List sessions with optional status filter.

        Args:
            status: Filter by status (active/ended/handoff) or None for all
            limit: Maximum number of sessions to return
            offset: Offset for pagination

        Returns:
            List of session summary dicts
        """
        try:
            if status:
                sessions = await self.repo.execute(
                    """
                    SELECT s.session_id, s.ref, s.patient_id, s.status, s.started_at, s.last_turn_at, s.ended_at, s.tags,
                           p.preferred_call, p.name_zh, p.name_en,
                           (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.session_id) as message_count,
                           (SELECT COUNT(*) FROM handoffs h WHERE h.session_id = s.session_id) as handoff_count
                    FROM sessions s
                    LEFT JOIN patients p ON s.patient_id = p.patient_id
                    WHERE s.status = ?
                    ORDER BY s.started_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    (status, limit, offset),
                    fetch_all=True,
                )
            else:
                sessions = await self.repo.execute(
                    """
                    SELECT s.session_id, s.ref, s.patient_id, s.status, s.started_at, s.last_turn_at, s.ended_at, s.tags,
                           p.preferred_call, p.name_zh, p.name_en,
                           (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.session_id) as message_count,
                           (SELECT COUNT(*) FROM handoffs h WHERE h.session_id = s.session_id) as handoff_count
                    FROM sessions s
                    LEFT JOIN patients p ON s.patient_id = p.patient_id
                    ORDER BY s.started_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    (limit, offset),
                    fetch_all=True,
                )

            # Parse tags in each session
            for session in sessions:
                session["tags"] = json.loads(session["tags"])
                session["has_handoff"] = session["handoff_count"] > 0

            return sessions
        except Exception as e:
            logger.error(f"Failed to list sessions: {e}", exc_info=True)
            return []

    async def get_session_detail(self, session_id: str) -> dict[str, Any] | None:
        """Get detailed session information including messages, events, traces, handoffs.

        Args:
            session_id: Session identifier

        Returns:
            Dict with session, messages, events, traces, handoffs or None if not found
        """
        try:
            snapshot = await self.load_session(session_id)
            if not snapshot:
                return None

            # Load events
            events = await self.repo.execute(
                """
                SELECT event_type, turn_no, payload_json, created_at
                FROM session_events
                WHERE session_id = ?
                ORDER BY created_at
                """,
                (session_id,),
                fetch_all=True,
            )

            # Load traces
            traces = await self.repo.execute(
                """
                SELECT turn_id, json
                FROM traces
                WHERE session_id = ?
                ORDER BY created_at
                """,
                (session_id,),
                fetch_all=True,
            )

            # Parse trace JSON
            for trace in traces:
                trace["data"] = json.loads(trace["json"])

            # Load handoffs
            handoffs = await self.repo.execute(
                """
                SELECT id, reason, transcript_excerpt, status, created_at
                FROM handoffs
                WHERE session_id = ?
                ORDER BY created_at
                """,
                (session_id,),
                fetch_all=True,
            )

            return {
                "session": {
                    "session_id": snapshot.session_id,
                    "ref": snapshot.ref,
                    "patient_id": snapshot.patient_id,
                    "status": snapshot.status,
                    "lang_mode": snapshot.lang_mode,
                    "started_at": snapshot.started_at,
                    "ended_at": snapshot.ended_at,
                    "staff_note": snapshot.staff_note,
                    "tags": snapshot.tags,
                },
                "messages": snapshot.messages,
                "events": events,
                "traces": traces,
                "handoffs": handoffs,
            }
        except Exception as e:
            logger.error(f"Failed to get session detail {session_id}: {e}", exc_info=True)
            return None
