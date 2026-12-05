"""Domain logic for clinic scheduling and resolution."""
from app.domain.clinic import Clinic, Doctor, Branch, Service, load_clinic
from app.domain.resolver import resolve_doctor, resolve_branch
from app.domain.schedule import Slot, find_available, doctor_slots
from app.domain.names import resolve_name, NameResolution

__all__ = [
    "Clinic",
    "Doctor",
    "Branch",
    "Service",
    "load_clinic",
    "resolve_doctor",
    "resolve_branch",
    "Slot",
    "find_available",
    "doctor_slots",
    "resolve_name",
    "NameResolution",
]
