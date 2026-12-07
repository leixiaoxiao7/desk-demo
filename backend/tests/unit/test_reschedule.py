"""Unit tests for reschedule action (T26)."""
import pytest
from datetime import datetime, timedelta
from app.domain.actions import ActionService
from app.domain.repo import Repository
from app.protocol.errors import DomainError, ErrorCode
from app import clock


@pytest.fixture
def clinic_data():
    """Minimal clinic data for testing."""
    return {
        "group": {"cancel_cutoff_minutes": 120},
        "doctors": [{"id": "dr_lee", "name": {"yue": "李醫生", "zh": "李医生", "en": "Dr. Lee"}, "branch": "mkt"}],
        "branches": [{"id": "mkt", "name": {"yue": "旺角", "zh": "旺角", "en": "Mong Kok"}}],
        "services": [{"id": "gp", "name": {"yue": "家庭醫學", "zh": "家庭医学", "en": "General Practice"}}],
    }


@pytest.fixture
async def repo(tmp_path):
    """Create a test repository."""
    db_path = tmp_path / "test.db"
    repo = Repository(db_path)
    await repo.initialize()
    return repo


@pytest.fixture
async def action_service(repo, clinic_data):
    """Create an action service."""
    return ActionService(repo, clinic_data)


class MockSession:
    """Mock session for testing."""
    def __init__(self, session_id: str, patient_id: str | None = None):
        self.session_id = session_id
        self.patient_id = patient_id
        self.offered_slots = set()


@pytest.mark.asyncio
async def test_reschedule_success(repo, action_service):
    """Test successful reschedule from one slot to another."""
    session = MockSession("sess_1")

    # Insert an existing appointment
    old_start = (clock.now() + timedelta(hours=5)).isoformat()
    await repo.insert_appointment(
        ref="123456",
        doctor_id="dr_lee",
        branch_id="mkt",
        service_id="gp",
        start=old_start,
        patient_name="陳大明",
        phone="98765432",
        patient_id=None,
        relation=None,
        status="booked",
        created_by="assistant",
        created_at=clock.now().isoformat(),
    )

    # New slot (3 hours later)
    new_start = (clock.now() + timedelta(hours=8)).isoformat()
    session.offered_slots.add(("dr_lee", new_start))

    # Build payload
    payload = {
        "ref": "123456",
        "doctor_id": "dr_lee",
        "branch_id": "mkt",
        "service_id": "gp",
        "start": new_start,
        "old_start": old_start,
        "patient_name": "陳大明",
        "phone": "98765432",
        "patient_id": None,
        "relation": None,
    }

    # Create a minimal view
    from app.protocol.views import ActionView, ActionLine
    view = ActionView(
        action_id="",
        version=1,
        kind="reschedule",
        status="pending",
        payload_hash="",
        expires_at="",
        title="改期",
        lines=[ActionLine(label="預約編號", value="123456")],
    )

    # Propose and confirm
    pending = await action_service.propose(session, "reschedule", payload, view)
    result = await action_service.confirm(session, pending.action_id, pending.version, pending.payload_hash)

    assert result["ok"] is True
    assert result["kind"] == "reschedule"

    # Verify appointment was updated (start stored in canonical
    # "YYYY-MM-DDTHH:MM" form regardless of the payload's seconds/tz)
    from app.domain.schedule import normalize_start
    appt = await repo.execute("SELECT * FROM appointments WHERE ref = '123456'", fetch_one=True)
    assert appt["start"] == normalize_start(new_start)
    assert appt["doctor_id"] == "dr_lee"
    assert appt["status"] == "booked"


@pytest.mark.asyncio
async def test_reschedule_too_late(repo, action_service):
    """Test reschedule fails when within cutoff window."""
    session = MockSession("sess_2")

    # Insert an appointment that starts in 90 minutes (less than 2-hour cutoff)
    old_start = (clock.now() + timedelta(minutes=90)).isoformat()
    await repo.insert_appointment(
        ref="234567",
        doctor_id="dr_lee",
        branch_id="mkt",
        service_id="gp",
        start=old_start,
        patient_name="黃小花",
        phone="91234567",
        patient_id=None,
        relation=None,
        status="booked",
        created_by="assistant",
        created_at=clock.now().isoformat(),
    )

    # New slot
    new_start = (clock.now() + timedelta(hours=5)).isoformat()
    session.offered_slots.add(("dr_lee", new_start))

    payload = {
        "ref": "234567",
        "doctor_id": "dr_lee",
        "branch_id": "mkt",
        "service_id": "gp",
        "start": new_start,
        "old_start": old_start,
        "patient_name": "黃小花",
        "phone": "91234567",
        "patient_id": None,
        "relation": None,
    }

    from app.protocol.views import ActionView, ActionLine
    view = ActionView(
        action_id="",
        version=1,
        kind="reschedule",
        status="pending",
        payload_hash="",
        expires_at="",
        title="改期",
        lines=[ActionLine(label="預約編號", value="234567")],
    )

    pending = await action_service.propose(session, "reschedule", payload, view)

    # Confirm should fail with CANCEL_TOO_LATE
    with pytest.raises(DomainError) as exc_info:
        await action_service.confirm(session, pending.action_id, pending.version, pending.payload_hash)

    assert exc_info.value.code == ErrorCode.CANCEL_TOO_LATE


@pytest.mark.asyncio
async def test_reschedule_slot_not_offered(repo, action_service):
    """Test propose fails when slot was not offered in session."""
    session = MockSession("sess_3")

    # Insert existing appointment
    old_start = (clock.now() + timedelta(hours=5)).isoformat()
    await repo.insert_appointment(
        ref="345678",
        doctor_id="dr_lee",
        branch_id="mkt",
        service_id="gp",
        start=old_start,
        patient_name="李三",
        phone="92345678",
        patient_id=None,
        relation=None,
        status="booked",
        created_by="assistant",
        created_at=clock.now().isoformat(),
    )

    # New slot (but NOT in offered_slots)
    new_start = (clock.now() + timedelta(hours=8)).isoformat()

    payload = {
        "ref": "345678",
        "doctor_id": "dr_lee",
        "branch_id": "mkt",
        "service_id": "gp",
        "start": new_start,
        "old_start": old_start,
        "patient_name": "李三",
        "phone": "92345678",
        "patient_id": None,
        "relation": None,
    }

    from app.protocol.views import ActionView, ActionLine
    view = ActionView(
        action_id="",
        version=1,
        kind="reschedule",
        status="pending",
        payload_hash="",
        expires_at="",
        title="改期",
        lines=[ActionLine(label="預約編號", value="345678")],
    )

    # Propose should fail with SLOT_NOT_OFFERED
    with pytest.raises(DomainError) as exc_info:
        await action_service.propose(session, "reschedule", payload, view)

    assert exc_info.value.code == ErrorCode.SLOT_NOT_OFFERED
