"""SQLite repository for patients, appointments, and other persisted data."""
import asyncio
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


class Repository:
    """SQLite repository with thread-safe access."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    async def initialize(self) -> None:
        """Create tables and enable WAL mode."""
        await self._execute_script("""
            PRAGMA foreign_keys = ON;
            PRAGMA journal_mode = WAL;

            CREATE TABLE IF NOT EXISTS patients (
              patient_id TEXT PRIMARY KEY,
              phone TEXT NOT NULL UNIQUE,
              name_zh TEXT,
              name_en TEXT,
              surname_zh TEXT,
              surname_en TEXT,
              preferred_call TEXT,
              spelling_note TEXT,
              reading_aliases TEXT NOT NULL DEFAULT '{}',
              lang_pref TEXT,
              consent_memory INTEGER NOT NULL DEFAULT 0,
              needs_name_review INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS family_members (
              member_id TEXT PRIMARY KEY,
              patient_id TEXT NOT NULL REFERENCES patients(patient_id) ON DELETE CASCADE,
              relation TEXT NOT NULL,
              name_zh TEXT,
              name_en TEXT,
              spelling_note TEXT,
              reading_aliases TEXT NOT NULL DEFAULT '{}',
              needs_name_review INTEGER NOT NULL DEFAULT 0,
              proxy_confirmed_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appointments (
              ref TEXT PRIMARY KEY,
              doctor_id TEXT NOT NULL,
              branch_id TEXT NOT NULL,
              service_id TEXT NOT NULL,
              start TEXT NOT NULL,
              patient_name TEXT NOT NULL,
              phone TEXT NOT NULL,
              patient_id TEXT REFERENCES patients(patient_id) ON DELETE SET NULL,
              relation TEXT,
              status TEXT NOT NULL CHECK (status IN ('booked', 'cancelled')),
              created_by TEXT NOT NULL DEFAULT 'seed' CHECK (created_by IN ('seed', 'assistant')),
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS ux_slot_booked ON appointments(doctor_id, start) WHERE status = 'booked';

            CREATE TABLE IF NOT EXISTS action_log (
              action_id TEXT NOT NULL,
              version INTEGER NOT NULL,
              kind TEXT NOT NULL,
              session_id TEXT NOT NULL,
              payload_hash TEXT NOT NULL,
              result_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              PRIMARY KEY (action_id, version)
            );

            CREATE TABLE IF NOT EXISTS traces (
              turn_id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL,
              created_at TEXT NOT NULL,
              json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS handoffs (
              id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL,
              reason TEXT NOT NULL,
              transcript_excerpt TEXT NOT NULL,
              created_at TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'open'
            );

            CREATE TABLE IF NOT EXISTS soft_memories (
              id TEXT PRIMARY KEY,
              patient_id TEXT NOT NULL,
              text TEXT NOT NULL,
              embedding BLOB NOT NULL,
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
              session_id TEXT PRIMARY KEY,
              patient_id TEXT REFERENCES patients(patient_id) ON DELETE SET NULL,
              status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended', 'handoff')),
              lang_mode TEXT NOT NULL,
              last_user_lang TEXT,
              last_reply_lang TEXT,
              pending_action_id TEXT,
              pending_version INTEGER,
              pending_kind TEXT,
              pending_status TEXT,
              pending_payload_json TEXT,
              pending_payload_hash TEXT,
              pending_expires_at TEXT,
              started_at TEXT NOT NULL,
              last_turn_at TEXT,
              ended_at TEXT,
              staff_note TEXT,
              tags TEXT NOT NULL DEFAULT '[]',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_sessions_status ON sessions(status);
            CREATE INDEX IF NOT EXISTS ix_sessions_patient ON sessions(patient_id) WHERE patient_id IS NOT NULL;
            CREATE INDEX IF NOT EXISTS ix_sessions_started ON sessions(started_at DESC);

            CREATE TABLE IF NOT EXISTS messages (
              message_id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
              turn_no INTEGER NOT NULL,
              seq INTEGER NOT NULL,
              role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
              text TEXT NOT NULL,
              lang TEXT,
              source_labels TEXT,
              sender_type TEXT NOT NULL DEFAULT 'ai',
              created_at TEXT NOT NULL,
              UNIQUE (session_id, turn_no, seq)
            );
            CREATE INDEX IF NOT EXISTS ix_messages_session_turn ON messages(session_id, turn_no, seq);

            CREATE TABLE IF NOT EXISTS session_events (
              event_id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
              turn_no INTEGER,
              event_type TEXT NOT NULL,
              payload_json TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_events_session ON session_events(session_id, created_at);

            CREATE INDEX IF NOT EXISTS ix_traces_session ON traces(session_id, created_at DESC);
        """)

        # Migrate existing DBs: add needs_name_review column if missing
        try:
            await self.execute("ALTER TABLE patients ADD COLUMN needs_name_review INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass  # Column already exists

        try:
            await self.execute("ALTER TABLE family_members ADD COLUMN needs_name_review INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass  # Column already exists

        # Display label for relations the fixed enum cannot express (外公/外婆
        # … stored on top of relation='other'). NULL → fall back to the enum map.
        try:
            await self.execute("ALTER TABLE family_members ADD COLUMN relation_label TEXT")
        except sqlite3.OperationalError:
            pass  # Column already exists

        try:
            await self.execute("ALTER TABLE messages ADD COLUMN sender_type TEXT NOT NULL DEFAULT 'ai'")
        except sqlite3.OperationalError:
            pass  # Column already exists

        # Sessions get a human-readable call reference (会话编号), shown
        # across patient / desk / reception views instead of the raw id.
        try:
            await self.execute("ALTER TABLE sessions ADD COLUMN ref TEXT")
        except sqlite3.OperationalError:
            pass  # Column already exists
        await self.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_sessions_ref "
            "ON sessions(ref) WHERE ref IS NOT NULL"
        )
        # Backfill rows created before the ref existed.
        import secrets as _secrets

        missing = await self.execute(
            "SELECT session_id FROM sessions WHERE ref IS NULL", fetch_all=True
        )
        for row in missing:
            for _attempt in range(5):
                try:
                    await self.execute(
                        "UPDATE sessions SET ref = ? WHERE session_id = ?",
                        (f"C{_secrets.randbelow(1_000_000):06d}", row["session_id"]),
                    )
                    break
                except sqlite3.IntegrityError:
                    continue  # Ref collision, retry with a fresh number

    def _get_connection(self) -> sqlite3.Connection:
        """Get or create connection (not thread-safe, use _lock)."""
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    async def _execute_script(self, script: str) -> None:
        """Execute SQL script in thread pool."""

        def run():
            with self._lock:
                conn = self._get_connection()
                conn.executescript(script)
                conn.commit()

        await asyncio.to_thread(run)

    async def execute(
        self, sql: str, params: tuple | dict = (), *, fetch_one: bool = False, fetch_all: bool = False
    ) -> Any:
        """Execute a query and optionally fetch results."""

        def run():
            with self._lock:
                conn = self._get_connection()
                cursor = conn.execute(sql, params)
                if fetch_one:
                    row = cursor.fetchone()
                    return dict(row) if row else None
                if fetch_all:
                    return [dict(r) for r in cursor.fetchall()]
                conn.commit()
                return cursor.lastrowid

        return await asyncio.to_thread(run)

    async def execute_many(self, sql: str, params_list: list[tuple | dict]) -> None:
        """Execute many inserts/updates in a single transaction."""

        def run():
            with self._lock:
                conn = self._get_connection()
                conn.executemany(sql, params_list)
                conn.commit()

        await asyncio.to_thread(run)

    async def transaction(self, queries: list[tuple[str, tuple | dict]]) -> None:
        """Execute multiple queries in a single transaction."""

        def run():
            with self._lock:
                conn = self._get_connection()
                try:
                    for sql, params in queries:
                        conn.execute(sql, params)
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise

        await asyncio.to_thread(run)

    async def insert_patient(
        self,
        patient_id: str,
        phone: str,
        name_zh: str | None,
        name_en: str | None,
        surname_zh: str | None,
        surname_en: str | None,
        preferred_call: str | None,
        spelling_note: str | None,
        reading_aliases: dict[str, str],
        lang_pref: str | None,
        consent_memory: bool,
        created_at: str,
    ) -> None:
        """Insert a patient record."""
        await self.execute(
            """
            INSERT INTO patients (patient_id, phone, name_zh, name_en, surname_zh, surname_en,
                                  preferred_call, spelling_note, reading_aliases, lang_pref,
                                  consent_memory, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                phone,
                name_zh,
                name_en,
                surname_zh,
                surname_en,
                preferred_call,
                spelling_note,
                json.dumps(reading_aliases, ensure_ascii=False),
                lang_pref,
                1 if consent_memory else 0,
                created_at,
                created_at,
            ),
        )

    async def insert_family_member(
        self,
        member_id: str,
        patient_id: str,
        relation: str,
        name_zh: str | None,
        name_en: str | None,
        spelling_note: str | None,
        reading_aliases: dict[str, str],
        proxy_confirmed_at: str | None,
        created_at: str,
        relation_label: str | None = None,
    ) -> None:
        """Insert a family member record."""
        await self.execute(
            """
            INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                        spelling_note, reading_aliases, proxy_confirmed_at,
                                        created_at, updated_at, relation_label)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                member_id,
                patient_id,
                relation,
                name_zh,
                name_en,
                spelling_note,
                json.dumps(reading_aliases, ensure_ascii=False),
                proxy_confirmed_at,
                created_at,
                created_at,
                relation_label,
            ),
        )

    async def insert_appointment(
        self,
        ref: str,
        doctor_id: str,
        branch_id: str,
        service_id: str,
        start: str,
        patient_name: str,
        phone: str,
        patient_id: str | None,
        relation: str | None,
        status: str,
        created_by: str,
        created_at: str,
    ) -> None:
        """Insert an appointment record."""
        await self.execute(
            """
            INSERT INTO appointments (ref, doctor_id, branch_id, service_id, start, patient_name,
                                      phone, patient_id, relation, status, created_by, created_at,
                                      updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ref,
                doctor_id,
                branch_id,
                service_id,
                start,
                patient_name,
                phone,
                patient_id,
                relation,
                status,
                created_by,
                created_at,
                created_at,
            ),
        )

    async def get_booked_slots(self) -> list[tuple[str, str]]:
        """Get all booked (doctor_id, start) slots."""
        rows = await self.execute(
            "SELECT doctor_id, start FROM appointments WHERE status = 'booked'", fetch_all=True
        )
        return [(r["doctor_id"], r["start"]) for r in rows]

    async def update_appointment_schedule(self, ref: str, doctor_id: str, start: str, updated_at: str) -> None:
        """Update appointment doctor and start time (for reschedule)."""
        await self.execute(
            "UPDATE appointments SET doctor_id = ?, start = ?, updated_at = ? WHERE ref = ? AND status = 'booked'",
            (doctor_id, start, updated_at, ref),
        )

    async def update_handoff_status(self, handoff_id: str, status: str) -> None:
        """Update handoff status."""
        await self.execute(
            "UPDATE handoffs SET status = ? WHERE id = ?",
            (status, handoff_id),
        )

    async def insert_handoff(
        self,
        handoff_id: str,
        session_id: str,
        reason: str,
        transcript_excerpt: str,
        created_at: str,
    ) -> None:
        """Insert a handoff record."""
        await self.execute(
            """
            INSERT INTO handoffs (id, session_id, reason, transcript_excerpt, created_at, status)
            VALUES (?, ?, ?, ?, ?, 'open')
            """,
            (handoff_id, session_id, reason, transcript_excerpt, created_at),
        )

    async def list_handoffs(self, limit: int = 50) -> list[dict]:
        """List handoffs ordered by created_at DESC."""
        rows = await self.execute(
            """
            SELECT id, reason, transcript_excerpt, created_at, status
            FROM handoffs
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
            fetch_all=True,
        )
        return rows

    async def list_today_assistant_appointments(self, today_iso_date: str) -> list[dict]:
        """List today's assistant-created booked appointments with doctor and service names.

        Args:
            today_iso_date: ISO date string (e.g., '2026-12-07')

        Returns:
            List of dicts with: ref, patient_name, phone, start, doctor_name, service_name
        """
        rows = await self.execute(
            """
            SELECT a.ref, a.patient_name, a.phone, a.start, a.doctor_id, a.service_id
            FROM appointments a
            WHERE a.created_by = 'assistant'
              AND a.status = 'booked'
              AND a.start LIKE ? || '%'
            ORDER BY a.start
            """,
            (today_iso_date,),
            fetch_all=True,
        )
        return rows

    def query_appointments(
        self,
        patient_id: str | None = None,
        status: str | None = None,
        order_by: str = "start",
    ) -> list[dict]:
        """Query appointments with optional filters (synchronous)."""
        if order_by not in ("start", "ref", "created_at"):
            order_by = "start"
        sql = "SELECT * FROM appointments WHERE 1=1"
        params: list = []
        if patient_id:
            sql += " AND patient_id = ?"
            params.append(patient_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += f" ORDER BY {order_by}"
        with self._lock:
            conn = self._get_connection()
            cursor = conn.execute(sql, tuple(params))
            return [dict(r) for r in cursor.fetchall()]

    async def query_patients_by_phone(self, phone: str) -> list[dict]:
        """Query patients by phone number.

        Args:
            phone: Phone number to search for

        Returns:
            List of patient records matching the phone number
        """
        rows = await self.execute(
            """
            SELECT patient_id, phone, name_zh, name_en, surname_zh, surname_en,
                   preferred_call, spelling_note, reading_aliases, lang_pref,
                   consent_memory, created_at, updated_at
            FROM patients
            WHERE phone = ?
            """,
            (phone,),
            fetch_all=True,
        )
        return rows

    async def clear_all_data(self) -> None:
        """Clear all data from all tables."""
        await self._execute_script("""
            DELETE FROM soft_memories;
            DELETE FROM handoffs;
            DELETE FROM traces;
            DELETE FROM action_log;
            DELETE FROM appointments;
            DELETE FROM family_members;
            DELETE FROM patients;
        """)

    async def close(self) -> None:
        """Close the database connection."""

        def run():
            with self._lock:
                if self._conn:
                    self._conn.close()
                    self._conn = None

        await asyncio.to_thread(run)
