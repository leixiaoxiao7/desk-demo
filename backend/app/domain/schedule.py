"""Scheduling logic for finding available appointment slots."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Protocol

from app.clock import now as get_now
from app.domain.clinic import Clinic, Lang
from app.protocol.errors import DomainError, ErrorCode


def normalize_start(s: str) -> str:
    """Normalize an ISO datetime string to canonical "YYYY-MM-DDTHH:MM".

    Accepts naive or tz-aware ISO forms (with/without seconds, "T" or space
    separator). All times in this system are clinic-local wall times, so the
    wall clock is kept as-is and any timezone offset is dropped rather than
    converted. Raises ValueError for unparseable input.
    """
    dt = datetime.fromisoformat(s.strip())
    return dt.replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M")


@dataclass(frozen=True)
class Slot:
    """Available appointment slot."""
    doctor_id: str
    branch_id: str
    service_id: str
    start: datetime  # ISO format with timezone


class AppointmentRepo(Protocol):
    """Protocol for appointment repository."""
    def is_slot_booked(self, doctor_id: str, start: datetime) -> bool:
        """Check if a slot is already booked."""
        ...


def doctor_slots(clinic: Clinic, doctor_id: str, d: date) -> list[datetime]:
    """Generate all possible slots for a doctor on a given date.

    Takes intersection of doctor's schedule and group opening hours.
    Returns empty list for closed_dates.

    Args:
        clinic: Clinic data
        doctor_id: Doctor ID
        d: Date to check

    Returns:
        List of datetime objects for each 30-minute slot
    """
    from zoneinfo import ZoneInfo

    # Check if the date is in closed_dates
    if d.isoformat() in clinic.group.closed_dates:
        return []

    doctor = clinic.get_doctor(doctor_id)
    if not doctor:
        return []

    # Get day of week
    weekday = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][d.weekday()]

    # Get doctor's schedule for this day
    doctor_parts = doctor.schedule.get(weekday, [])
    if not doctor_parts:
        return []

    # Get group's opening for this day
    group_parts = clinic.group.opening.get(weekday, [])
    if not group_parts:
        return []

    # Intersection
    parts_of_day = [p for p in doctor_parts if p in group_parts]
    if not parts_of_day:
        return []

    # Generate slots
    tz = ZoneInfo(clinic.group.timezone)
    slots = []

    for part in parts_of_day:
        start_str, end_str = clinic.group.sessions[part]
        start_time = datetime.strptime(start_str, "%H:%M").time()
        end_time = datetime.strptime(end_str, "%H:%M").time()

        current = datetime.combine(d, start_time, tzinfo=tz)
        end_dt = datetime.combine(d, end_time, tzinfo=tz)

        while current < end_dt:
            slots.append(current)
            current += timedelta(minutes=clinic.group.slot_minutes)

    return slots


def find_available(
    clinic: Clinic,
    repo: AppointmentRepo,
    now: datetime,
    *,
    doctor_ids: list[str] | None = None,
    branch_ids: list[str] | None = None,
    d: date | None = None,
    at_time: time | None = None,
    part_of_day: str = "",
    service_id: str | None = None,
    doctor_language: Lang | None = None,
    earliest: bool = False,
    limit: int = 6,
) -> list[Slot]:
    """Find available appointment slots.

    Args:
        clinic: Clinic data
        repo: Appointment repository
        now: Current datetime (for min_lead_minutes)
        doctor_ids: Optional list of doctor IDs to filter
        branch_ids: Optional list of branch IDs to filter
        d: Optional specific date
        at_time: Optional specific time (requires d)
        part_of_day: "morning" or "afternoon" to filter by time
        service_id: Optional service ID to filter
        doctor_language: Optional language requirement
        earliest: If True with d, scan from d onwards; if False, only check d
        limit: Maximum number of slots to return

    Returns:
        List of Slot objects, sorted by start time (earliest first)

    Raises:
        DomainError: Various error codes based on validation failures
    """
    # Rule 7: at_time requires d
    if at_time is not None and d is None:
        raise DomainError(ErrorCode.TOOL_ARGS_INVALID, message="at_time requires date d")

    # Rule 1: Filter candidate doctors
    candidate_doctors = []

    # Start with all doctors or filtered by doctor_ids
    if doctor_ids:
        for doc_id in doctor_ids:
            doctor = clinic.get_doctor(doc_id)
            if doctor:
                candidate_doctors.append(doctor)
    else:
        candidate_doctors = list(clinic.doctors)

    # Filter by branch_ids
    if branch_ids:
        candidate_doctors = [d for d in candidate_doctors if d.branch in branch_ids]

    # Filter by service_id
    if service_id:
        candidate_doctors = [d for d in candidate_doctors if service_id in d.services]
        if not candidate_doctors:
            raise DomainError(ErrorCode.SERVICE_NOT_OFFERED)

    # Filter by doctor_language
    if doctor_language:
        candidate_doctors = [d for d in candidate_doctors if doctor_language in d.languages]

    if not candidate_doctors:
        if service_id:
            raise DomainError(ErrorCode.SERVICE_NOT_OFFERED)
        else:
            raise DomainError(ErrorCode.DOCTOR_NOT_FOUND)

    # Rule 2: Determine date range
    today = now.date()
    horizon_date = today + timedelta(days=clinic.group.booking_horizon_days)

    if d is None:
        # Scan from today to horizon
        start_date = today
        end_date = horizon_date
    else:
        # Validate the given date
        if d < today:
            raise DomainError(ErrorCode.DATE_OUT_OF_RANGE, message="Date is in the past")
        if d > horizon_date:
            raise DomainError(
                ErrorCode.DATE_OUT_OF_RANGE,
                message=f"Date is beyond booking horizon ({clinic.group.booking_horizon_days} days)"
            )

        # Rule 3: Check if it's a closed date
        if d.isoformat() in clinic.group.closed_dates:
            raise DomainError(ErrorCode.CLINIC_CLOSED, message=f"Clinic is closed on {d}")

        if earliest:
            # Scan from d to horizon
            start_date = d
            end_date = horizon_date
        else:
            # Only check d
            start_date = d
            end_date = d

    # Rule 4: Calculate minimum start time
    min_start = now + timedelta(minutes=clinic.group.min_lead_minutes)

    # Collect all available slots
    all_slots = []

    current_date = start_date
    while current_date <= end_date:
        # Skip closed dates
        if current_date.isoformat() not in clinic.group.closed_dates:
            for doctor in candidate_doctors:
                for slot_dt in doctor_slots(clinic, doctor.id, current_date):
                    # Rule 4: Exclude slots before min_start
                    if slot_dt < min_start:
                        continue

                    # Rule 5: Filter by part_of_day
                    if part_of_day:
                        if part_of_day == "morning" and slot_dt.hour >= 12:
                            continue
                        if part_of_day == "afternoon" and slot_dt.hour < 12:
                            continue

                    # Check if slot is not booked
                    if not repo.is_slot_booked(doctor.id, slot_dt):
                        all_slots.append(
                            Slot(
                                doctor_id=doctor.id,
                                branch_id=doctor.branch,
                                service_id=service_id or doctor.services[0],
                                start=slot_dt,
                            )
                        )

        current_date += timedelta(days=1)

    # Rule 7: Sort by at_time proximity if provided
    if at_time and d:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(clinic.group.timezone)
        target_dt = datetime.combine(d, at_time, tzinfo=tz)

        # Separate: exact match vs others
        exact_match = []
        others = []

        for slot in all_slots:
            if slot.start == target_dt:
                exact_match.append(slot)
            else:
                others.append(slot)

        # Sort others by distance to target_dt
        others.sort(key=lambda s: (abs((s.start - target_dt).total_seconds()), s.doctor_id))

        # Exact match first, then others
        all_slots = exact_match + others
    else:
        # Rule 6: Sort by start time, then doctor_id
        all_slots.sort(key=lambda s: (s.start, s.doctor_id))

    # Return up to limit
    return all_slots[:limit]
