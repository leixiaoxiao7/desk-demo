"""Tests for ActionService."""
import json
from datetime import datetime, timedelta

import pytest

from app import clock
from app.domain.actions import ACTION_TTL_S, ActionService, compute_payload_hash
from app.domain.repo import Repository
from app.protocol.errors import DomainError, ErrorCode
from app.protocol.views import ActionLine, ActionView


class MockSession:
    """Mock session for testing."""

    def __init__(self, session_id: str, patient_id: str | None = None):
        self.session_id = session_id
        self.patient_id = patient_id
        self.offered_slots: set[tuple[str, str]] = set()


@pytest.fixture
async def repo(tmp_path):
    """Create a fresh repository."""
    db_path = tmp_path / "test.db"
    r = Repository(db_path)
    await r.initialize()
    yield r
    await r.close()


@pytest.fixture
def clinic_data():
    """Minimal clinic data."""
    return {"group": {"cancel_cutoff_minutes": 120}}


@pytest.fixture
def service(repo, clinic_data):
    """Create ActionService."""
    return ActionService(repo, clinic_data)


def make_view(kind: str, action_id: str = "A000001", version: int = 1) -> ActionView:
    """Create test ActionView."""
    return ActionView(
        action_id=action_id,
        version=version,
        kind=kind,
        status="pending",
        payload_hash="test_hash",
        expires_at=(clock.now() + timedelta(seconds=300)).isoformat(),
        title=f"Test {kind}",
        lines=[ActionLine(label="Test", value="Value")],
    )


@pytest.mark.asyncio
async def test_propose_book_requires_offered_slot(service):
    """Book must have slot in offered_slots."""
    session = MockSession("sess1")
    payload = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T10:00"}
    view = make_view("book")

    # Slot not offered
    with pytest.raises(DomainError) as exc:
        await service.propose(session, "book", payload, view)
    assert exc.value.code == ErrorCode.SLOT_NOT_OFFERED

    # Add to offered_slots
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    action = await service.propose(session, "book", payload, view)
    assert action.kind == "book"
    assert action.version == 1


@pytest.mark.asyncio
async def test_propose_same_kind_increments_version(service):
    """Proposing same kind increments version."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T10:00"}
    view = make_view("book")

    action1 = await service.propose(session, "book", payload, view)
    assert action1.version == 1

    # Same kind again
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T14:00"))
    payload2 = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T14:00"}
    action2 = await service.propose(session, "book", payload2, view)
    assert action2.action_id == action1.action_id
    assert action2.version == 2


@pytest.mark.asyncio
async def test_propose_different_kind_cancels_old(service):
    """Proposing different kind cancels old action."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    book_payload = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T10:00"}
    book_view = make_view("book")

    action1 = await service.propose(session, "book", book_payload, book_view)
    assert action1.status == "pending"

    # Different kind
    cancel_payload = {"ref": "123456", "doctor_id": "dr_chan_tm"}
    cancel_view = make_view("cancel")
    action2 = await service.propose(session, "cancel", cancel_payload, cancel_view)

    assert action2.action_id != action1.action_id
    assert action2.version == 1
    assert action1.status == "cancelled"


@pytest.mark.asyncio
async def test_confirm_stale_version_fails(service, repo):
    """Confirming with wrong version fails."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00",
        "patient_name": "Test",
        "phone": "12345678",
    }
    view = make_view("book")

    action1 = await service.propose(session, "book", payload, view)
    hash1 = action1.payload_hash

    # Propose v2
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T14:00"))
    payload2 = {**payload, "start": "2026-12-09T14:00"}
    action2 = await service.propose(session, "book", payload2, view)

    # Try to confirm v1
    with pytest.raises(DomainError) as exc:
        await service.confirm(session, action1.action_id, 1, hash1)
    assert exc.value.code == ErrorCode.ACTION_VERSION_STALE


@pytest.mark.asyncio
async def test_confirm_idempotent(service, repo):
    """Confirming same action twice returns cached result."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00",
        "patient_name": "Test",
        "phone": "12345678",
    }
    view = make_view("book")

    action = await service.propose(session, "book", payload, view)

    # First confirm
    result1 = await service.confirm(session, action.action_id, action.version, action.payload_hash)
    assert result1["ok"] is True
    assert result1["kind"] == "book"

    # Second confirm (idempotent)
    result2 = await service.confirm(session, action.action_id, action.version, action.payload_hash)
    assert result2 == result1

    # Check only one appointment created
    appts = await repo.execute("SELECT COUNT(*) as cnt FROM appointments", fetch_one=True)
    assert appts["cnt"] == 1


@pytest.mark.asyncio
async def test_confirm_expired_action_fails(service, repo, monkeypatch):
    """Confirming expired action fails."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T10:00"}
    view = make_view("book")

    action = await service.propose(session, "book", payload, view)

    # Mock clock to advance past expiration
    future_time = clock.now() + timedelta(seconds=ACTION_TTL_S + 1)
    monkeypatch.setattr(clock, "now", lambda: future_time)

    with pytest.raises(DomainError) as exc:
        await service.confirm(session, action.action_id, action.version, action.payload_hash)
    assert exc.value.code == ErrorCode.ACTION_EXPIRED
    assert action.status == "expired"


@pytest.mark.asyncio
async def test_book_creates_appointment_with_assistant(service, repo):
    """Booking creates appointment with created_by='assistant'."""
    # First create the patient that will be referenced
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00",
        "patient_name": "陳小明",
        "phone": "61234567",
        "patient_id": "P0001",
        "relation": "self",
    }
    view = make_view("book")

    action = await service.propose(session, "book", payload, view)
    result = await service.confirm(session, action.action_id, action.version, action.payload_hash)

    assert result["ok"] is True

    # Check appointment created
    appt = await repo.execute("SELECT * FROM appointments WHERE phone = ?", ("61234567",), fetch_one=True)
    assert appt is not None
    assert appt["doctor_id"] == "dr_chan_tm"
    assert appt["branch_id"] == "central"
    assert appt["service_id"] == "gp"
    assert appt["start"] == "2026-12-09T10:00"
    assert appt["patient_name"] == "陳小明"
    assert appt["patient_id"] == "P0001"
    assert appt["relation"] == "self"
    assert appt["status"] == "booked"
    assert appt["created_by"] == "assistant"


@pytest.mark.asyncio
async def test_book_slot_taken_fails(service, repo):
    """Booking already-taken slot fails."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))

    # Insert existing appointment
    await repo.insert_appointment(
        ref="999999",
        doctor_id="dr_chan_tm",
        branch_id="central",
        service_id="gp",
        start="2026-12-09T10:00",
        patient_name="Other",
        phone="99999999",
        patient_id=None,
        relation=None,
        status="booked",
        created_by="seed",
        created_at=clock.now().isoformat(),
    )

    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00",
        "patient_name": "Test",
        "phone": "12345678",
    }
    view = make_view("book")

    action = await service.propose(session, "book", payload, view)

    with pytest.raises(DomainError) as exc:
        await service.confirm(session, action.action_id, action.version, action.payload_hash)
    assert exc.value.code == ErrorCode.SLOT_TAKEN


@pytest.mark.asyncio
async def test_cancel_appointment(service, repo):
    """Cancelling appointment updates status."""
    # Create patient first
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    session = MockSession("sess1", patient_id="P0001")

    # Insert appointment far in future
    future_start = (clock.now() + timedelta(hours=5)).replace(microsecond=0).isoformat()
    await repo.insert_appointment(
        ref="123456",
        doctor_id="dr_chan_tm",
        branch_id="central",
        service_id="gp",
        start=future_start,
        patient_name="陳小明",
        phone="61234567",
        patient_id="P0001",
        relation="self",
        status="booked",
        created_by="assistant",
        created_at=clock.now().isoformat(),
    )

    payload = {"ref": "123456", "doctor_id": "dr_chan_tm", "start": future_start, "phone": "61234567"}
    view = make_view("cancel")

    action = await service.propose(session, "cancel", payload, view)
    result = await service.confirm(session, action.action_id, action.version, action.payload_hash)

    assert result["ok"] is True

    # Check appointment cancelled
    appt = await repo.execute("SELECT * FROM appointments WHERE ref = ?", ("123456",), fetch_one=True)
    assert appt["status"] == "cancelled"


@pytest.mark.asyncio
async def test_cancel_too_late_fails(service, repo):
    """Cancelling within cutoff period fails."""
    # Create patient first
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    session = MockSession("sess1", patient_id="P0001")

    # Insert appointment in 1 hour (within 2-hour cutoff)
    near_start = (clock.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    await repo.insert_appointment(
        ref="123456",
        doctor_id="dr_chan_tm",
        branch_id="central",
        service_id="gp",
        start=near_start,
        patient_name="陳小明",
        phone="61234567",
        patient_id="P0001",
        relation="self",
        status="booked",
        created_by="assistant",
        created_at=clock.now().isoformat(),
    )

    payload = {"ref": "123456", "doctor_id": "dr_chan_tm", "start": near_start, "phone": "61234567"}
    view = make_view("cancel")

    action = await service.propose(session, "cancel", payload, view)

    with pytest.raises(DomainError) as exc:
        await service.confirm(session, action.action_id, action.version, action.payload_hash)
    assert exc.value.code == ErrorCode.CANCEL_TOO_LATE


@pytest.mark.asyncio
async def test_profile_update_self_new_patient(service, repo):
    """Profile update for new patient creates record."""
    session = MockSession("sess1")
    payload = {
        "target": "self",
        "name": "張偉",
        "name_en": "Zhang Wei",
        "spelling_note": "弓長張，偉大嘅偉",
        "reading_aliases": {"張": "章"},
        "preferred_call": "張先生",
        "phone": "55555555",
        "consent_memory": True,
    }
    view = make_view("profile_update")

    action = await service.propose(session, "profile_update", payload, view)
    result = await service.confirm(session, action.action_id, action.version, action.payload_hash)

    assert result["ok"] is True

    # Check patient created
    patient = await repo.execute("SELECT * FROM patients WHERE phone = ?", ("55555555",), fetch_one=True)
    assert patient is not None
    assert patient["name_zh"] == "張偉"
    assert patient["name_en"] == "Zhang Wei"
    assert patient["surname_zh"] == "張"
    assert patient["surname_en"] == "Wei"
    assert patient["spelling_note"] == "弓長張，偉大嘅偉"
    assert json.loads(patient["reading_aliases"]) == {"張": "章"}
    assert patient["consent_memory"] == 1

    # Registering binds the session to the new patient so a follow-up booking
    # in the same conversation links to this profile instead of staying anonymous.
    assert session.patient_id == patient["patient_id"]


@pytest.mark.asyncio
async def test_profile_update_family_sets_proxy_confirmed_at(service, repo):
    """Family member profile update sets proxy_confirmed_at."""
    # First create patient
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    session = MockSession("sess1", patient_id="P0001")
    before_confirm = clock.now()

    payload = {
        "target": "family",
        "relation": "son",
        "name": "陳子軒",
        "name_en": "Chan Tsz Hin",
        "spelling_note": "耳東陳，子女嘅子",
        "reading_aliases": {},
    }
    view = make_view("profile_update")

    action = await service.propose(session, "profile_update", payload, view)
    result = await service.confirm(session, action.action_id, action.version, action.payload_hash)

    assert result["ok"] is True

    # Check family member created with proxy_confirmed_at
    member = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_one=True
    )
    assert member is not None
    assert member["name_zh"] == "陳子軒"
    assert member["relation"] == "son"
    assert member["proxy_confirmed_at"] is not None

    # Verify proxy_confirmed_at is recent
    confirmed_at = datetime.fromisoformat(member["proxy_confirmed_at"]).replace(tzinfo=clock.TIMEZONE)
    assert confirmed_at >= before_confirm


@pytest.mark.asyncio
async def test_forget_family_member(service, repo):
    """Forget action deletes family member."""
    # Setup patient with family
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )
    await repo.insert_family_member(
        member_id="F0001",
        patient_id="P0001",
        relation="son",
        name_zh="陳子軒",
        name_en=None,
        spelling_note=None,
        reading_aliases={},
        proxy_confirmed_at=clock.now().isoformat(),
        created_at=clock.now().isoformat(),
    )

    session = MockSession("sess1", patient_id="P0001")
    payload = {"item_id": "family:F0001", "text": "子軒"}
    view = make_view("forget")

    action = await service.propose(session, "forget", payload, view)
    result = await service.confirm(session, action.action_id, action.version, action.payload_hash)

    assert result["ok"] is True

    # Check family member deleted
    member = await repo.execute("SELECT * FROM family_members WHERE member_id = ?", ("F0001",), fetch_one=True)
    assert member is None


@pytest.mark.asyncio
async def test_forget_requires_identity(service, repo):
    """Forget action requires patient to be identified."""
    session = MockSession("sess1")  # No patient_id
    payload = {"item_id": "profile:name", "text": "Name"}
    view = make_view("forget")

    with pytest.raises(DomainError) as exc:
        await service.propose(session, "forget", payload, view)
    assert exc.value.code == ErrorCode.IDENTITY_REQUIRED


@pytest.mark.asyncio
async def test_cancel_action(service):
    """Cancel action marks status as cancelled."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T10:00"}
    view = make_view("book")

    action = await service.propose(session, "book", payload, view)
    assert action.status == "pending"

    cancelled = await service.cancel(session, action.action_id)
    assert cancelled.status == "cancelled"


@pytest.mark.asyncio
async def test_get_pending_checks_expiration(service, monkeypatch):
    """get_pending marks expired actions."""
    session = MockSession("sess1")
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    payload = {"doctor_id": "dr_chan_tm", "start": "2026-12-09T10:00"}
    view = make_view("book")

    action = await service.propose(session, "book", payload, view)
    assert action.status == "pending"

    # Advance time
    future_time = clock.now() + timedelta(seconds=ACTION_TTL_S + 1)
    monkeypatch.setattr(clock, "now", lambda: future_time)

    pending = service.get_pending(session.session_id)
    assert pending is not None
    assert pending.status == "expired"


@pytest.mark.asyncio
async def test_compute_payload_hash_canonical():
    """Payload hash is canonical (order-independent)."""
    payload1 = {"doctor_id": "dr_chan", "start": "2026-12-09T10:00", "branch_id": "central"}
    payload2 = {"start": "2026-12-09T10:00", "branch_id": "central", "doctor_id": "dr_chan"}

    hash1 = compute_payload_hash(payload1)
    hash2 = compute_payload_hash(payload2)

    assert hash1 == hash2
    assert len(hash1) == 64  # SHA256 hex


@pytest.mark.asyncio
async def test_profile_update_requires_consent_for_new(service, repo):
    """New profile requires consent_memory=true."""
    session = MockSession("sess1")
    payload = {
        "target": "self",
        "name": "Test",
        "phone": "12345678",
        "consent_memory": False,  # Not consented
    }
    view = make_view("profile_update")

    with pytest.raises(DomainError) as exc:
        await service.propose(session, "profile_update", payload, view)
    assert exc.value.code == ErrorCode.CONSENT_REQUIRED


@pytest.mark.asyncio
async def test_execute_book_detects_taken_slot_across_formats(service, repo):
    """A booked row in seed form ("2026-12-09T10:00") must block a tz-aware
    payload ("2026-12-09T10:00:00+08:00") for the same slot — raw string
    comparison never matched and allowed double-booking."""
    session = MockSession("sess_fmt")
    await repo.insert_appointment(
        ref="990011",
        doctor_id="dr_chan_tm",
        branch_id="central",
        service_id="gp",
        start="2026-12-09T10:00",
        patient_name="陳小明",
        phone="90000001",
        patient_id=None,
        relation=None,
        status="booked",
        created_by="seed",
        created_at=clock.now().isoformat(),
    )

    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00:00+08:00",
        "patient_name": "測試",
        "phone": "91112222",
        "patient_id": None,
        "relation": None,
    }
    # Offered slot in canonical form; tz-aware payload must still validate.
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00"))
    action = await service.propose(session, "book", payload, make_view("book"))

    with pytest.raises(DomainError) as exc:
        await service.confirm(session, action.action_id, action.version, action.payload_hash)
    assert exc.value.code == ErrorCode.SLOT_TAKEN


@pytest.mark.asyncio
async def test_execute_book_stores_canonical_start(service, repo):
    """Appointments are stored as "YYYY-MM-DDTHH:MM" whatever the payload form."""
    session = MockSession("sess_canon")
    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00:00+08:00",
        "patient_name": "測試",
        "phone": "91112222",
        "patient_id": None,
        "relation": None,
    }
    session.offered_slots.add(("dr_chan_tm", "2026-12-09T10:00:00+08:00"))
    action = await service.propose(session, "book", payload, make_view("book"))
    await service.confirm(session, action.action_id, action.version, action.payload_hash)

    row = await repo.execute(
        "SELECT * FROM appointments WHERE doctor_id = ?", ("dr_chan_tm",), fetch_one=True
    )
    assert row is not None
    assert row["start"] == "2026-12-09T10:00"


async def _seed_patient(repo, patient_id: str = "P0001", phone: str = "61234567", name_zh: str = "陳小明"):
    """Seed a minimal patient row for proxy-booking tests."""
    await repo.insert_patient(
        patient_id=patient_id,
        phone=phone,
        name_zh=name_zh,
        name_en=None,
        surname_zh=name_zh[0],
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )


def _proxy_payload(**overrides):
    """Payload shaped like tools._propose_booking output for a proxy booking."""
    payload = {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": "2026-12-09T10:00",
        "patient_name": "肖小",
        "phone": "61234567",
        "patient_id": "P0001",
        "for_whom": "other",
        "relation": None,
    }
    payload.update(overrides)
    return payload


async def _confirm_book(service, session, payload):
    session.offered_slots.add((payload["doctor_id"], payload["start"]))
    action = await service.propose(session, "book", payload, make_view("book"))
    return await service.confirm(session, action.action_id, action.version, action.payload_hash)


@pytest.mark.asyncio
async def test_book_other_syncs_family_member(service, repo):
    """Confirming a proxy booking records the relative in family_members."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_book(service, session, _proxy_payload())
    assert result["ok"] is True

    fam = await repo.execute("SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert fam is not None
    assert fam["relation"] == "other"
    assert fam["name_zh"] == "肖小"
    assert fam["proxy_confirmed_at"] is not None

    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt["relation"] == "other"


@pytest.mark.asyncio
async def test_book_other_invalid_relation_falls_back_to_other(service, repo):
    """A relation outside the Literal vocabulary is stored as 'other'."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_book(service, session, _proxy_payload(relation="外公"))
    assert result["ok"] is True

    fam = await repo.execute("SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert fam["relation"] == "other"
    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt["relation"] == "other"


@pytest.mark.asyncio
async def test_book_proxy_sync_idempotent_by_name(service, repo):
    """A second booking for the same named person does not duplicate the row."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    await _confirm_book(service, session, _proxy_payload())
    await _confirm_book(service, session, _proxy_payload(start="2026-12-09T14:00"))

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1
    assert rows[0]["proxy_confirmed_at"] is not None


@pytest.mark.asyncio
async def test_book_parent_relation_overwrites_name(service, repo):
    """§8.2: mother/father/spouse have one row each; re-saving overwrites the name."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    await _confirm_book(service, session, _proxy_payload(patient_name="陳太", relation="mother"))
    await _confirm_book(
        service, session, _proxy_payload(patient_name="林太", relation="mother", start="2026-12-09T14:00")
    )

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1
    assert rows[0]["name_zh"] == "林太"


@pytest.mark.asyncio
async def test_book_family_existing_member_inherits_relation(service, repo):
    """Booking for someone already in family_members keeps the stored relation."""
    await _seed_patient(repo)
    now_iso = clock.now().isoformat()
    await repo.execute(
        """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                       spelling_note, reading_aliases, needs_name_review,
                                       proxy_confirmed_at, created_at, updated_at)
           VALUES ('F0001', 'P0001', 'son', '李子軒', NULL, NULL, '{}', 0, NULL, ?, ?)""",
        (now_iso, now_iso),
    )
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_book(
        service, session, _proxy_payload(for_whom="family", patient_name="李子軒")
    )
    assert result["ok"] is True

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1  # no duplicate
    assert rows[0]["proxy_confirmed_at"] is not None  # backfilled by confirm

    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt["relation"] == "son"  # inherited from the member row


@pytest.mark.asyncio
async def test_book_self_creates_no_family_member(service, repo):
    """Self bookings never touch family_members and keep relation='self'."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_book(
        service, session, _proxy_payload(for_whom="self", patient_name="陳小明", relation="self")
    )
    assert result["ok"] is True

    fam = await repo.execute("SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert fam is None
    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt["relation"] == "self"


@pytest.mark.asyncio
async def test_book_sync_failure_does_not_fail_booking(service, repo, monkeypatch):
    """A family-sync error is swallowed; the booking stays authoritative."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    async def boom(*args, **kwargs):
        raise RuntimeError("db exploded")

    monkeypatch.setattr(service, "_sync_proxy_family", boom)

    result = await _confirm_book(service, session, _proxy_payload())
    assert result["ok"] is True

    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt is not None
    assert appt["status"] == "booked"


@pytest.mark.asyncio
async def test_book_kinship_name_creates_no_family_row(service, repo):
    """A proxy booking named with a bare kinship term (外婆) creates no
    placeholder family row; the appointment itself keeps relation 'other'."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_book(service, session, _proxy_payload(patient_name="外婆"))
    assert result["ok"] is True

    fam = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_one=True
    )
    assert fam is None
    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt["relation"] == "other"


@pytest.mark.asyncio
async def test_book_kinship_name_folds_into_unique_member(service, repo):
    """外婆 folds into the account's only 'other' member instead of duplicating her."""
    await _seed_patient(repo)
    now_iso = clock.now().isoformat()
    await repo.execute(
        """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                       spelling_note, reading_aliases, needs_name_review,
                                       proxy_confirmed_at, created_at, updated_at)
           VALUES ('F0001', 'P0001', 'other', '肖小', NULL, NULL, '{}', 0, NULL, ?, ?)""",
        (now_iso, now_iso),
    )
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_book(service, session, _proxy_payload(patient_name="外婆"))
    assert result["ok"] is True

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1  # no placeholder row for 外婆
    assert rows[0]["name_zh"] == "肖小"
    assert rows[0]["relation_label"] == "外婆"  # kinship term kept as display label
    assert rows[0]["proxy_confirmed_at"] is not None  # backfilled by the confirm
    appt = await repo.execute("SELECT * FROM appointments WHERE patient_id = ?", ("P0001",), fetch_one=True)
    assert appt["relation"] == "other"


async def _confirm_family_save(service, session, **payload_overrides):
    """Propose + confirm a family profile_update save."""
    payload = {
        "target": "family",
        "relation": "other",
        "name": "肖小",
        "name_en": None,
        "spelling_note": None,
        "reading_aliases": {},
    }
    payload.update(payload_overrides)
    action = await service.propose(session, "profile_update", payload, make_view("profile_update"))
    return await service.confirm(session, action.action_id, action.version, action.payload_hash)


@pytest.mark.asyncio
async def test_family_save_merges_kinship_placeholder(service, repo):
    """Saving the real name of a placeholder (外公) updates that row instead of
    creating a second 'other' member — 外公 and 肖小 stay one person."""
    await _seed_patient(repo)
    now_iso = clock.now().isoformat()
    await repo.execute(
        """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                       spelling_note, reading_aliases, needs_name_review,
                                       proxy_confirmed_at, created_at, updated_at)
           VALUES ('F0001', 'P0001', 'other', '外公', NULL, NULL, '{}', 0, ?, ?, ?)""",
        (now_iso, now_iso, now_iso),
    )
    session = MockSession("sess1", patient_id="P0001")

    result = await _confirm_family_save(service, session)
    assert result["ok"] is True

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1
    assert rows[0]["member_id"] == "F0001"  # placeholder row reused
    assert rows[0]["name_zh"] == "肖小"  # real name replaces the kinship term
    assert rows[0]["relation"] == "other"
    assert rows[0]["relation_label"] == "外公"  # the placeholder term becomes the label


@pytest.mark.asyncio
async def test_family_save_dedupes_same_name(service, repo):
    """Saving the same family member twice keeps a single row."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    assert (await _confirm_family_save(service, session))["ok"] is True
    assert (await _confirm_family_save(service, session, spelling_note="小=大个小"))["ok"] is True

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_family_save_mother_relation_overwrites(service, repo):
    """§8.2: one row per mother/father/spouse; re-saving overwrites the name."""
    await _seed_patient(repo)
    session = MockSession("sess1", patient_id="P0001")

    assert (await _confirm_family_save(service, session, relation="mother", name="曾美華"))["ok"] is True
    assert (await _confirm_family_save(service, session, relation="mother", name="林美華"))["ok"] is True

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 1
    assert rows[0]["name_zh"] == "林美華"


@pytest.mark.asyncio
async def test_family_save_two_placeholders_no_merge(service, repo):
    """Two same-relation placeholders make the match ambiguous — insert a new
    row rather than guess which relative the caller meant."""
    await _seed_patient(repo)
    now_iso = clock.now().isoformat()
    for mid, nm in (("F0001", "外公"), ("F0002", "外婆")):
        await repo.execute(
            """INSERT INTO family_members (member_id, patient_id, relation, name_zh, name_en,
                                           spelling_note, reading_aliases, needs_name_review,
                                           proxy_confirmed_at, created_at, updated_at)
               VALUES (?, 'P0001', 'other', ?, NULL, NULL, '{}', 0, ?, ?, ?)""",
            (mid, nm, now_iso, now_iso, now_iso),
        )
    session = MockSession("sess1", patient_id="P0001")

    assert (await _confirm_family_save(service, session))["ok"] is True

    rows = await repo.execute(
        "SELECT * FROM family_members WHERE patient_id = ?", ("P0001",), fetch_all=True
    )
    assert len(rows) == 3
