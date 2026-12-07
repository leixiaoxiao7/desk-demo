"""Integration test for reschedule flow with ENABLE_RESCHEDULE=true (T26)."""
import pytest
from datetime import timedelta
import os

from app import clock


@pytest.mark.skipif(
    os.environ.get("ENABLE_RESCHEDULE") != "true",
    reason="Requires ENABLE_RESCHEDULE=true"
)
@pytest.mark.asyncio
async def test_reschedule_integration_flow(monkeypatch):
    """Test reschedule tools are callable when ENABLE_RESCHEDULE=true."""
    # Import after env var is already set
    from app.deps import get_deps

    deps = get_deps()

    # Verify reschedule is enabled
    assert deps.settings.enable_reschedule is True

    # Verify manage_appointment skill has reschedule tools
    manage_skill = deps.skill_registry.get("manage_appointment")
    assert "find_available_slots" in manage_skill.tools
    assert "propose_reschedule" in manage_skill.tools

    # Seed a booked appointment
    old_start = (clock.now() + timedelta(hours=5)).isoformat()
    test_ref = f"T26{int(clock.now().timestamp())}"
    await deps.repo.insert_appointment(
        ref=test_ref,
        doctor_id="dr_chan_tm",
        branch_id="mkt",
        service_id="gp",
        start=old_start,
        patient_name="陳大明",
        phone="91234567",
        patient_id=None,
        relation=None,
        status="booked",
        created_by="assistant",
        created_at=clock.now().isoformat(),
    )

    # Create a mock session and turn
    class MockSession:
        def __init__(self):
            self.session_id = "test_sess_reschedule"
            self.patient_id = None
            self.offered_slots = set()

    class MockTurn:
        def __init__(self, session):
            self.session = session
            self.reply_lang = "yue"
            self._events = []

        async def emit(self, event_type, data):
            self._events.append((event_type, data))

    session = MockSession()
    turn = MockTurn(session)

    # New slot (8 hours from now)
    new_slot_start = (clock.now() + timedelta(hours=8)).isoformat()
    session.offered_slots.add(("dr_chan_tm", new_slot_start))

    # Call propose_reschedule
    tool_registry = deps.tool_registry
    propose_reschedule = tool_registry.get_impl("propose_reschedule")

    args = {
        "ref": test_ref,
        "new_slot_start": new_slot_start,
        "phone": "91234567",
    }

    result = await propose_reschedule(args, turn, deps)

    # Verify result
    assert result["tool"] == "propose_reschedule"
    assert result["kind"] == "reschedule"
    assert result["action_id"].startswith("A")
    assert result["vars"]["ref"] == test_ref

    # Verify action was proposed
    pending = deps.action_service.get_pending(session.session_id)
    assert pending is not None
    assert pending.kind == "reschedule"
    assert pending.payload["ref"] == test_ref
    from app.domain.schedule import normalize_start
    assert pending.payload["start"] == normalize_start(new_slot_start)

    # Confirm the action
    confirm_result = await deps.action_service.confirm(
        session,
        pending.action_id,
        pending.version,
        pending.payload_hash,
    )

    assert confirm_result["ok"] is True
    assert confirm_result["kind"] == "reschedule"

    # Verify DB was updated
    appt = await deps.repo.execute(
        f"SELECT * FROM appointments WHERE ref = '{test_ref}'",
        fetch_one=True,
    )

    assert appt is not None
    assert appt["start"] == normalize_start(new_slot_start)
    assert appt["doctor_id"] == "dr_chan_tm"
    assert appt["status"] == "booked"
