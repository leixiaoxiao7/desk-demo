"""ActionService for managing pending actions (book, cancel, profile_update, forget)."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app import clock
from app.domain.names import kinship_relation
from app.domain.repo import Repository
from app.domain.schedule import normalize_start
from app.protocol.errors import DomainError, ErrorCode
from app.protocol.views import ActionLine, ActionView

ActionKind = Literal["book", "reschedule", "cancel", "profile_update", "forget"]
ActionStatus = Literal["pending", "executed", "cancelled", "expired", "failed"]

ACTION_TTL_S = 300  # 5 minutes

# Kept in sync with app.memory.profile_store.Relation; importing it here would
# invert the domain -> memory layering.
_PROXY_RELATIONS = frozenset({"mother", "father", "son", "daughter", "spouse", "sibling", "other"})


class SessionContext(Protocol):
    """Minimal session interface needed by ActionService."""

    session_id: str
    patient_id: str | None
    offered_slots: set[tuple[str, str]]  # (doctor_id, start)


class PendingAction(BaseModel):
    """Pending action waiting for user confirmation."""

    action_id: str
    session_id: str
    kind: ActionKind
    version: int
    payload: dict[str, Any]
    payload_hash: str
    view: ActionView
    status: ActionStatus
    created_at: datetime
    expires_at: datetime

    def is_expired(self, now: datetime) -> bool:
        """Check if action has expired."""
        return now >= self.expires_at


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """Compute canonical hash of payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ActionService:
    """Service for proposing and confirming user actions."""

    def __init__(self, repo: Repository, clinic_data: dict[str, Any], session_repo=None):
        self.repo = repo
        self.clinic_data = clinic_data
        self.session_repo = session_repo
        self._pending: dict[str, PendingAction] = {}  # session_id -> action

    def _generate_action_id(self) -> str:
        """Generate unique action ID."""
        return f"A{secrets.randbelow(1_000_000):06d}"

    def _validate_book_propose(self, session: SessionContext, payload: dict[str, Any]) -> None:
        """Validate booking proposal."""
        doctor_id = payload.get("doctor_id")
        start = payload.get("start")

        if not doctor_id or not start:
            raise DomainError(ErrorCode.TOOL_ARGS_INVALID, "Missing doctor_id or start")

        # Rule 9: slot must be in session.offered_slots (normalize both
        # sides: offered slots and payloads may differ in seconds/tz form)
        slot_key = (doctor_id, normalize_start(start))
        offered = {(doc, normalize_start(s)) for doc, s in session.offered_slots}
        if slot_key not in offered:
            raise DomainError(
                ErrorCode.SLOT_NOT_OFFERED,
                f"Slot {doctor_id} at {start} was not offered in this session",
            )

    def _validate_cancel_propose(self, session: SessionContext, payload: dict[str, Any]) -> None:
        """Validate cancellation proposal."""
        ref = payload.get("ref")
        if not ref:
            raise DomainError(ErrorCode.TOOL_ARGS_INVALID, "Missing ref")

        # Cutoff check will be done in confirm with up-to-date time

    def _validate_profile_update_propose(self, session: SessionContext, payload: dict[str, Any]) -> None:
        """Validate profile update proposal."""
        target = payload.get("target")
        if target not in ("self", "family"):
            raise DomainError(ErrorCode.TOOL_ARGS_INVALID, f"Invalid target: {target}")

        # Consent check for new profile
        if target == "self" and not session.patient_id:
            consent_memory = payload.get("consent_memory", False)
            if not consent_memory:
                raise DomainError(ErrorCode.CONSENT_REQUIRED, "Consent required for new profile")

    def _validate_forget_propose(self, session: SessionContext, payload: dict[str, Any]) -> None:
        """Validate forget proposal."""
        item_id = payload.get("item_id")
        if not item_id:
            raise DomainError(ErrorCode.TOOL_ARGS_INVALID, "Missing item_id")

        if not session.patient_id:
            raise DomainError(ErrorCode.IDENTITY_REQUIRED, "Must be identified to forget")

    def _validate_reschedule_propose(self, session: SessionContext, payload: dict[str, Any]) -> None:
        """Validate reschedule proposal."""
        ref = payload.get("ref")
        start = payload.get("start")
        old_start = payload.get("old_start")
        doctor_id = payload.get("doctor_id")

        if not ref or not start or not old_start or not doctor_id:
            raise DomainError(ErrorCode.TOOL_ARGS_INVALID, "Missing ref, start, old_start, or doctor_id")

        # Rule 9: slot must be in session.offered_slots (normalized, see above)
        slot_key = (doctor_id, normalize_start(start))
        offered = {(doc, normalize_start(s)) for doc, s in session.offered_slots}
        if slot_key not in offered:
            raise DomainError(
                ErrorCode.SLOT_NOT_OFFERED,
                f"Slot {doctor_id} at {start} was not offered in this session",
            )

    async def propose(
        self, session: SessionContext, kind: ActionKind, payload: dict[str, Any], view: ActionView
    ) -> PendingAction:
        """Propose a new action for confirmation.

        Validates the action and either creates a new pending action or updates the existing one.
        """
        # Validate based on kind
        if kind == "book":
            self._validate_book_propose(session, payload)
        elif kind == "cancel":
            self._validate_cancel_propose(session, payload)
        elif kind == "profile_update":
            self._validate_profile_update_propose(session, payload)
        elif kind == "forget":
            self._validate_forget_propose(session, payload)
        elif kind == "reschedule":
            self._validate_reschedule_propose(session, payload)

        now_dt = clock.now()
        payload_hash = compute_payload_hash(payload)

        # Check existing pending action
        existing = self._pending.get(session.session_id)

        if existing:
            if existing.kind == kind:
                # Same kind: increment version
                action_id = existing.action_id
                version = existing.version + 1
            else:
                # Different kind: cancel old, create new
                existing.status = "cancelled"
                action_id = self._generate_action_id()
                version = 1
        else:
            # No existing action
            action_id = self._generate_action_id()
            version = 1

        action = PendingAction(
            action_id=action_id,
            session_id=session.session_id,
            kind=kind,
            version=version,
            payload=payload,
            payload_hash=payload_hash,
            view=view,
            status="pending",
            created_at=now_dt,
            expires_at=now_dt + timedelta(seconds=ACTION_TTL_S),
        )

        self._pending[session.session_id] = action

        # Mirror onto the in-memory session state so every subsequent `state`
        # event carries the card. _build_state reads session.pending; without
        # this, the next empty audio clip in continuous mode emits pending=None
        # and the confirmation card vanishes right after it appears. Store the
        # dumped dict: the outbox serializes with plain json.dumps.
        if hasattr(session, "pending"):
            session.pending = view.model_dump()

        # Write event to database
        if self.session_repo:
            import asyncio
            asyncio.create_task(self.session_repo.write_event(
                session_id=session.session_id,
                turn_no=None,  # Action events are session-level
                event_type="action_proposed" if version == 1 else "action_updated",
                payload={
                    "action_id": action_id,
                    "version": version,
                    "kind": kind,
                    "status": "pending",
                },
                created_at=now_dt.isoformat(),
            ))

            # Also update session's pending fields
            asyncio.create_task(self.session_repo.update_session_pending(
                session_id=session.session_id,
                action_id=action_id,
                version=version,
                kind=kind,
                status="pending",
                payload_json=json.dumps(payload, ensure_ascii=False),
                payload_hash=payload_hash,
                expires_at=action.expires_at.isoformat(),
            ))

        return action

    async def confirm(
        self, session: SessionContext, action_id: str, version: int, payload_hash: str
    ) -> dict[str, Any]:
        """Confirm and execute a pending action.

        Returns action_result event payload: {ok, kind, view?, error_code?}
        """
        now_dt = clock.now()

        # Get pending action
        pending = self._pending.get(session.session_id)
        if not pending or pending.action_id != action_id:
            raise DomainError(ErrorCode.ACTION_NOT_FOUND, "Action not found")

        # Check if already executed (idempotency)
        log_entry = await self.repo.execute(
            "SELECT result_json FROM action_log WHERE action_id = ? AND version = ?",
            (action_id, version),
            fetch_one=True,
        )
        if log_entry:
            # Already executed, return cached result
            return json.loads(log_entry["result_json"])

        # Check status
        if pending.status != "pending":
            raise DomainError(ErrorCode.ACTION_NOT_PENDING, f"Action status is {pending.status}")

        # Check version and hash
        if pending.version != version or pending.payload_hash != payload_hash:
            raise DomainError(ErrorCode.ACTION_VERSION_STALE, "Action version or payload has changed")

        # Check expiration
        if pending.is_expired(now_dt):
            pending.status = "expired"
            pending.view.status = "expired"
            raise DomainError(ErrorCode.ACTION_EXPIRED, "Action has expired")

        # Execute based on kind
        try:
            if pending.kind == "book":
                await self._execute_book(session, pending, now_dt)
            elif pending.kind == "cancel":
                await self._execute_cancel(session, pending, now_dt)
            elif pending.kind == "profile_update":
                await self._execute_profile_update(session, pending, now_dt)
            elif pending.kind == "forget":
                await self._execute_forget(session, pending, now_dt)
            elif pending.kind == "reschedule":
                await self._execute_reschedule(session, pending, now_dt)

            pending.status = "executed"
            pending.view.status = "executed"
            result = {"ok": True, "kind": pending.kind, "view": pending.view.model_dump()}
        except DomainError as e:
            pending.status = "failed"
            pending.view.status = "failed"
            result = {"ok": False, "kind": pending.kind, "error_code": e.code}
            # Re-raise so caller can handle
            raise

        # Store result in action_log
        await self.repo.execute(
            """
            INSERT INTO action_log (action_id, version, kind, session_id, payload_hash, result_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                action_id,
                version,
                pending.kind,
                session.session_id,
                payload_hash,
                json.dumps(result, ensure_ascii=False),
                now_dt.isoformat(),
            ),
        )

        # Write action_result event to database
        if self.session_repo:
            import asyncio
            asyncio.create_task(self.session_repo.write_event(
                session_id=session.session_id,
                turn_no=None,
                event_type="action_result",
                payload=result,
                created_at=now_dt.isoformat(),
            ))

            # Update session's pending to null (action executed)
            asyncio.create_task(self.session_repo.update_session_pending(
                session_id=session.session_id,
                action_id=None,
                version=None,
                kind=None,
                status=None,
                payload_json=None,
                payload_hash=None,
                expires_at=None,
            ))

        return result

    async def _execute_book(self, session: SessionContext, action: PendingAction, now_dt: datetime) -> None:
        """Execute booking action."""
        payload = action.payload

        # Re-validate slot is still available
        doctor_id = payload["doctor_id"]
        start = payload["start"]

        # Canonical "YYYY-MM-DDTHH:MM" form for comparison and storage;
        # legacy rows may carry seconds/tz, so normalize both sides.
        start = normalize_start(start)

        # Check if slot is already taken
        booked = await self.repo.get_booked_slots()
        booked_set = {(doc, normalize_start(s)) for doc, s in booked}
        if (doctor_id, start) in booked_set:
            raise DomainError(ErrorCode.SLOT_TAKEN, f"Slot {doctor_id} at {start} is now taken")

        # Best-effort: record proxy-booked relatives in the account's family
        # profile (§8.2 dedupe) so the staff relationship graph and family
        # facts reflect them. The booking is authoritative — a sync failure
        # must never fail it.
        relation = payload.get("relation")
        if relation != "self" and relation not in _PROXY_RELATIONS:
            relation = None
        if (
            payload.get("for_whom", "self") != "self"
            and payload.get("patient_id")
            and payload.get("patient_name")
        ):
            try:
                relation = (
                    await self._sync_proxy_family(
                        str(payload["patient_id"]),
                        str(payload["patient_name"]),
                        relation or "other",
                        now_dt,
                    )
                    or relation
                )
            except Exception:
                pass  # family sync is opportunistic; booking must succeed

        # Generate ref
        ref = f"{secrets.randbelow(1_000_000):06d}"

        # Insert appointment
        await self.repo.insert_appointment(
            ref=ref,
            doctor_id=doctor_id,
            branch_id=payload["branch_id"],
            service_id=payload["service_id"],
            start=start,
            patient_name=payload["patient_name"],
            phone=payload["phone"],
            patient_id=payload.get("patient_id"),
            relation=relation,
            status="booked",
            created_by="assistant",
            created_at=now_dt.isoformat(),
        )

        # Update view with ref
        action.view.lines.append(ActionLine(label="Reference", value=ref))

    async def _execute_cancel(self, session: SessionContext, action: PendingAction, now_dt: datetime) -> None:
        """Execute cancellation action."""
        payload = action.payload
        ref = payload["ref"]

        # Get appointment
        appt = await self.repo.execute(
            "SELECT * FROM appointments WHERE ref = ? AND status = 'booked'", (ref,), fetch_one=True
        )

        if not appt:
            raise DomainError(ErrorCode.APPOINTMENT_NOT_FOUND, "Appointment not found")

        # Check ownership
        if session.patient_id:
            # Identified: must match patient_id or phone
            if appt["patient_id"] != session.patient_id:
                patient_phone = await self._get_patient_phone(session.patient_id)
                if appt["phone"] != patient_phone:
                    raise DomainError(ErrorCode.APPOINTMENT_NOT_FOUND, "Appointment not found")
        else:
            # Not identified: must match phone in payload
            if appt["phone"] != payload.get("phone"):
                raise DomainError(ErrorCode.APPOINTMENT_NOT_FOUND, "Appointment not found")

        # Check cutoff (2 hours before start)
        start_dt = datetime.fromisoformat(appt["start"]).replace(tzinfo=clock.TIMEZONE)
        cutoff_minutes = self.clinic_data.get("group", {}).get("cancel_cutoff_minutes", 120)
        if now_dt + timedelta(minutes=cutoff_minutes) >= start_dt:
            raise DomainError(ErrorCode.CANCEL_TOO_LATE, "Too late to cancel (less than 2 hours before)")

        # Update status
        await self.repo.execute(
            "UPDATE appointments SET status = 'cancelled', updated_at = ? WHERE ref = ?",
            (now_dt.isoformat(), ref),
        )

    async def _execute_reschedule(self, session: SessionContext, action: PendingAction, now_dt: datetime) -> None:
        """Execute reschedule action."""
        payload = action.payload
        ref = payload["ref"]
        new_start = payload["start"]
        new_doctor_id = payload["doctor_id"]

        # Get appointment
        appt = await self.repo.execute(
            "SELECT * FROM appointments WHERE ref = ? AND status = 'booked'", (ref,), fetch_one=True
        )

        if not appt:
            raise DomainError(ErrorCode.APPOINTMENT_NOT_FOUND, "Appointment not found")

        # Check cutoff (same as cancel - 2 hours before the ORIGINAL start time)
        old_start_dt = datetime.fromisoformat(appt["start"]).replace(tzinfo=clock.TIMEZONE)
        cutoff_minutes = self.clinic_data.get("group", {}).get("cancel_cutoff_minutes", 120)
        if now_dt + timedelta(minutes=cutoff_minutes) >= old_start_dt:
            raise DomainError(ErrorCode.CANCEL_TOO_LATE, "Too late to reschedule (less than 2 hours before)")

        # Verify new slot is still available (excluding this appointment's
        # current slot). Normalize both sides to "YYYY-MM-DDTHH:MM" (see
        # _execute_book).
        new_start = normalize_start(new_start)
        booked = await self.repo.get_booked_slots()
        current_slot = (appt["doctor_id"], normalize_start(appt["start"]))
        booked_filtered = {(doc, normalize_start(s)) for doc, s in booked} - {current_slot}

        if (new_doctor_id, new_start) in booked_filtered:
            raise DomainError(ErrorCode.SLOT_TAKEN, f"Slot {new_doctor_id} at {new_start} is now taken")

        # Update appointment
        await self.repo.update_appointment_schedule(ref, new_doctor_id, new_start, now_dt.isoformat())

    async def _execute_profile_update(
        self, session: SessionContext, action: PendingAction, now_dt: datetime
    ) -> None:
        """Execute profile update action."""
        payload = action.payload
        target = payload["target"]

        if target == "self":
            await self._update_self_profile(session, payload, now_dt)
        elif target == "family":
            await self._update_family_member(session, payload, now_dt)

    async def _update_self_profile(
        self, session: SessionContext, payload: dict[str, Any], now_dt: datetime
    ) -> None:
        """Update patient's own profile."""
        phone = payload.get("phone")
        is_new_patient = not session.patient_id

        if is_new_patient:
            # New profile: check phone not already taken
            existing = await self.repo.execute(
                "SELECT patient_id FROM patients WHERE phone = ?", (phone,), fetch_one=True
            )
            if existing:
                raise DomainError(ErrorCode.IDENTITY_REQUIRED, "Phone already belongs to another patient")

            # Generate new patient_id
            patient_id = await self._generate_patient_id()
        else:
            patient_id = session.patient_id

        # Extract surname
        name_zh = payload.get("name")
        name_en = payload.get("name_en")
        surname_zh = self._extract_surname_zh(name_zh)
        surname_en = self._extract_surname_en(name_en)

        # Set needs_name_review if name was changed from heard
        needs_name_review = 1 if payload.get("changed_from_heard") else 0

        # Upsert patient
        await self.repo.execute(
            """
            INSERT INTO patients (patient_id, phone, name_zh, name_en, surname_zh, surname_en,
                                  preferred_call, spelling_note, reading_aliases, lang_pref,
                                  consent_memory, needs_name_review, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(patient_id) DO UPDATE SET
                name_zh = excluded.name_zh,
                name_en = excluded.name_en,
                surname_zh = excluded.surname_zh,
                surname_en = excluded.surname_en,
                preferred_call = excluded.preferred_call,
                spelling_note = excluded.spelling_note,
                reading_aliases = excluded.reading_aliases,
                lang_pref = excluded.lang_pref,
                consent_memory = excluded.consent_memory,
                needs_name_review = excluded.needs_name_review,
                updated_at = excluded.updated_at
            """,
            (
                patient_id,
                phone,
                name_zh,
                name_en,
                surname_zh,
                surname_en,
                payload.get("preferred_call"),
                payload.get("spelling_note"),
                json.dumps(payload.get("reading_aliases", {}), ensure_ascii=False),
                None,  # lang_pref set by language detection
                1 if payload.get("consent_memory") else 0,
                needs_name_review,
                now_dt.isoformat(),
                now_dt.isoformat(),
            ),
        )

        # A caller who just registered is now identified: bind the session to
        # the new patient_id so the rest of this conversation (and any follow-up
        # booking) links to the profile instead of staying anonymous.
        # load_context reloads the profile from session.patient_id next turn.
        if is_new_patient:
            session.patient_id = patient_id
            if self.session_repo:
                await self.session_repo.update_session_patient(session.session_id, patient_id)

    async def _update_family_member(
        self, session: SessionContext, payload: dict[str, Any], now_dt: datetime
    ) -> None:
        """Update family member profile."""
        if not session.patient_id:
            raise DomainError(ErrorCode.IDENTITY_REQUIRED, "Must be identified to add family")

        member_id = payload.get("member_id")
        merged_label = None
        if not member_id:
            # Reuse an existing row for the same person (exact name, §8.2
            # relation match, or a kinship placeholder this save names) instead
            # of inserting a duplicate.
            found = await self._find_family_member_id(
                session.patient_id, payload["relation"], payload.get("name"), payload.get("name_en")
            )
            if found:
                member_id, previous_name = found
                # A replaced kinship placeholder (外公) becomes the relation
                # label — the person finally gets their real name, the
                # relationship wording is kept.
                if kinship_relation(previous_name) is not None:
                    merged_label = previous_name.strip()
        if not member_id:
            # Generate new member_id
            member_id = await self._generate_family_member_id()

        relation = payload["relation"]
        name_zh = payload.get("name")
        name_en = payload.get("name_en")

        # Set needs_name_review if name was changed from heard
        needs_name_review = 1 if payload.get("changed_from_heard") else 0

        # Upsert family member with proxy_confirmed_at set to now
        await self.repo.execute(
            """
            INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                        spelling_note, reading_aliases, needs_name_review,
                                        proxy_confirmed_at, created_at, updated_at, relation_label)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(member_id) DO UPDATE SET
                name_zh = excluded.name_zh,
                name_en = excluded.name_en,
                spelling_note = excluded.spelling_note,
                reading_aliases = excluded.reading_aliases,
                needs_name_review = excluded.needs_name_review,
                proxy_confirmed_at = excluded.proxy_confirmed_at,
                relation_label = COALESCE(excluded.relation_label, family_members.relation_label),
                updated_at = excluded.updated_at
            """,
            (
                member_id,
                session.patient_id,
                relation,
                name_zh,
                name_en,
                payload.get("spelling_note"),
                json.dumps(payload.get("reading_aliases", {}), ensure_ascii=False),
                needs_name_review,
                now_dt.isoformat(),  # proxy_confirmed_at set on confirm
                now_dt.isoformat(),
                now_dt.isoformat(),
                merged_label,
            ),
        )

    async def _execute_forget(self, session: SessionContext, action: PendingAction, now_dt: datetime) -> None:
        """Execute forget action."""
        if not session.patient_id:
            raise DomainError(ErrorCode.IDENTITY_REQUIRED, "Must be identified to forget")

        payload = action.payload
        item_id = payload["item_id"]

        if item_id == "all":
            # Delete everything
            await self.repo.execute("DELETE FROM family_members WHERE patient_id = ?", (session.patient_id,))
            await self.repo.execute("DELETE FROM patients WHERE patient_id = ?", (session.patient_id,))
            # Note: soft memories would be deleted via SoftMemory interface (T12)
        elif item_id.startswith("profile:"):
            # Clear specific profile field
            field = item_id.split(":", 1)[1]
            if field in ("name", "preferred_call", "spelling_note"):
                col = "name_zh" if field == "name" else field
                await self.repo.execute(
                    f"UPDATE patients SET {col} = NULL, updated_at = ? WHERE patient_id = ?",
                    (now_dt.isoformat(), session.patient_id),
                )
        elif item_id.startswith("family:"):
            # Delete family member
            member_id = item_id.split(":", 1)[1]
            await self.repo.execute(
                "DELETE FROM family_members WHERE member_id = ? AND patient_id = ?",
                (member_id, session.patient_id),
            )
        elif item_id.startswith("soft:"):
            # Soft memory deletion - stub for now (T12)
            # In full implementation: soft_memory.delete(session.patient_id, memory_id)
            pass
        else:
            raise DomainError(ErrorCode.MEMORY_NOT_FOUND, f"Unknown item_id: {item_id}")

    async def cancel(self, session: SessionContext, action_id: str) -> PendingAction:
        """Cancel a pending action."""
        pending = self._pending.get(session.session_id)
        if not pending or pending.action_id != action_id:
            raise DomainError(ErrorCode.ACTION_NOT_FOUND, "Action not found")

        pending.status = "cancelled"
        pending.view.status = "cancelled"
        return pending

    def get_pending(self, session_id: str) -> PendingAction | None:
        """Get pending action for session, checking expiration."""
        pending = self._pending.get(session_id)
        if pending and pending.status == "pending" and pending.is_expired(clock.now()):
            pending.status = "expired"
            pending.view.status = "expired"
        return pending

    def discard(self, session_id: str) -> None:
        """Drop the stored action for a session (e.g. after reporting expiry).

        Idempotent confirm results still come from action_log; this only
        clears the in-memory slot so a stale card stops intercepting the
        caller's later "好".
        """
        self._pending.pop(session_id, None)

    async def _generate_patient_id(self) -> str:
        """Generate next patient ID."""
        row = await self.repo.execute(
            "SELECT patient_id FROM patients ORDER BY patient_id DESC LIMIT 1", fetch_one=True
        )
        if row:
            last_id = row["patient_id"]
            num = int(last_id[1:]) + 1
        else:
            num = 3  # Start from P0003 (P0001, P0002 are seed)
        return f"P{num:04d}"

    async def _find_family_member_id(
        self, patient_id: str, relation: str, name_zh: str | None, name_en: str | None
    ) -> tuple[str, str] | None:
        """Find the family row a save should update instead of duplicating.

        Returns (member_id, current_display_name) so the caller can keep the
        old kinship term as relation_label when a placeholder gets its real
        name. Order: exact name match; mother/father/spouse match by relation
        (§8.2, one row each); then a unique placeholder row named with a bare
        kinship term (外公/外婆 …) whose implied relation matches.
        """
        if name_zh or name_en:
            row = await self.repo.execute(
                "SELECT member_id, name_zh, name_en FROM family_members WHERE patient_id = ?"
                " AND (name_zh = ? OR name_en = ?)",
                (patient_id, name_zh or "", name_en or ""),
                fetch_one=True,
            )
            if row:
                return str(row["member_id"]), str(row.get("name_zh") or row.get("name_en") or "")

        if relation in ("mother", "father", "spouse"):
            row = await self.repo.execute(
                "SELECT member_id, name_zh, name_en FROM family_members WHERE patient_id = ? AND relation = ?",
                (patient_id, relation),
                fetch_one=True,
            )
            if row:
                return str(row["member_id"]), str(row.get("name_zh") or row.get("name_en") or "")

        rows = await self.repo.execute(
            "SELECT member_id, relation, name_zh, name_en FROM family_members WHERE patient_id = ?",
            (patient_id,),
            fetch_all=True,
        )
        placeholders = [
            r
            for r in rows
            if kinship_relation(r.get("name_zh") or r.get("name_en")) == relation
        ]
        if len(placeholders) == 1:
            r = placeholders[0]
            return str(r["member_id"]), str(r.get("name_zh") or r.get("name_en") or "")
        return None

    async def _generate_family_member_id(self) -> str:
        """Generate next family member ID."""
        row = await self.repo.execute(
            "SELECT member_id FROM family_members ORDER BY member_id DESC LIMIT 1", fetch_one=True
        )
        if row:
            last_id = row["member_id"]
            num = int(last_id[1:]) + 1
        else:
            num = 2  # Start from F0002 (F0001 is seed)
        return f"F{num:04d}"

    async def _sync_proxy_family(
        self, patient_id: str, name: str, relation: str, now_dt: datetime
    ) -> str | None:
        """Best-effort upsert of a proxy-booked relative into family_members.

        Dedupe follows §8.2: mother/father/spouse match by relation (one row
        each; re-saving overwrites the name), other relations match by exact
        name. The caller's booking-card confirmation counts as proxy
        authorization, so proxy_confirmed_at is set on new rows. Returns the
        stored member's relation so the appointment can inherit it.
        """
        implied = kinship_relation(name)
        if implied is not None:
            # A bare kinship term (外婆/外公/妈妈 …) is a relation reference,
            # not a person's name. Never create a family row named with it:
            # fold into the account's unique member of that relation when one
            # exists; otherwise leave the booking as an appointment-proxy
            # record (the staff graph shows it as 代约).
            rows = await self.repo.execute(
                "SELECT member_id, relation FROM family_members"
                " WHERE patient_id = ? AND relation = ?",
                (patient_id, implied),
                fetch_all=True,
            )
            now_iso = now_dt.isoformat()
            if len(rows) == 1:
                # For enum-expressible relations the enum map is enough; for
                # "other" (grandparents, uncles …) keep the caller's kinship
                # term as the display label so staff see 外公 instead of 其他.
                await self.repo.execute(
                    "UPDATE family_members"
                    " SET proxy_confirmed_at = COALESCE(proxy_confirmed_at, ?),"
                    "     relation_label = COALESCE(relation_label, ?),"
                    "     updated_at = ?"
                    " WHERE member_id = ?",
                    (now_iso, name if implied == "other" else None, now_iso, rows[0]["member_id"]),
                )
                return str(rows[0]["relation"])
            return implied

        is_parent_spouse = relation in ("mother", "father", "spouse")
        if is_parent_spouse:
            row = await self.repo.execute(
                "SELECT member_id, relation FROM family_members WHERE patient_id = ? AND relation = ?",
                (patient_id, relation),
                fetch_one=True,
            )
        else:
            row = await self.repo.execute(
                "SELECT member_id, relation FROM family_members WHERE patient_id = ?"
                " AND (name_zh = ? OR name_en = ?)",
                (patient_id, name, name),
                fetch_one=True,
            )

        now_iso = now_dt.isoformat()
        # Names containing CJK go to name_zh, anything else to name_en.
        is_zh = any("一" <= ch <= "鿿" for ch in name)
        if row:
            if is_parent_spouse:
                await self.repo.execute(
                    """UPDATE family_members
                       SET name_zh = ?, name_en = ?,
                           proxy_confirmed_at = COALESCE(proxy_confirmed_at, ?),
                           updated_at = ?
                       WHERE member_id = ?""",
                    (name if is_zh else None, None if is_zh else name, now_iso, now_iso, row["member_id"]),
                )
            else:
                await self.repo.execute(
                    "UPDATE family_members"
                    " SET proxy_confirmed_at = COALESCE(proxy_confirmed_at, ?), updated_at = ?"
                    " WHERE member_id = ?",
                    (now_iso, now_iso, row["member_id"]),
                )
            return str(row["relation"])

        member_id = await self._generate_family_member_id()
        await self.repo.execute(
            """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                           spelling_note, reading_aliases, needs_name_review,
                                           proxy_confirmed_at, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, NULL, '{}', 0, ?, ?, ?)""",
            (
                member_id,
                patient_id,
                relation,
                name if is_zh else None,
                None if is_zh else name,
                now_iso,
                now_iso,
                now_iso,
            ),
        )
        return relation

    async def _get_patient_phone(self, patient_id: str) -> str | None:
        """Get patient phone number."""
        row = await self.repo.execute(
            "SELECT phone FROM patients WHERE patient_id = ?", (patient_id,), fetch_one=True
        )
        return row["phone"] if row else None

    def _extract_surname_zh(self, name_zh: str | None) -> str | None:
        """Extract Chinese surname."""
        if not name_zh:
            return None
        compound = ["歐陽", "欧阳", "司徒", "上官", "諸葛", "诸葛", "司馬", "司马"]
        for cs in compound:
            if name_zh.startswith(cs):
                return cs
        return name_zh[0] if name_zh else None

    def _extract_surname_en(self, name_en: str | None) -> str | None:
        """Extract English surname (last word)."""
        if not name_en:
            return None
        words = name_en.strip().split()
        return words[-1] if words else None
