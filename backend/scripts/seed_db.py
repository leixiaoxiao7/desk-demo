"""Seed the database with demo data."""
import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

# Add backend to path so we can import app
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.domain.repo import Repository


def _extract_surname_zh(name_zh: str | None) -> str | None:
    """Extract Chinese surname from name."""
    if not name_zh:
        return None
    # Compound surnames
    compound = ["歐陽", "欧阳", "司徒", "上官", "諸葛", "诸葛", "司馬", "司马"]
    for cs in compound:
        if name_zh.startswith(cs):
            return cs
    return name_zh[0] if name_zh else None


def _extract_surname_en(name_en: str | None) -> str | None:
    """Extract English surname (last word) from name."""
    if not name_en:
        return None
    words = name_en.strip().split()
    return words[-1] if words else None


async def seed_database(db_path: Path, reset: bool = False) -> None:
    """Seed the database with patients, appointments, and family members."""
    repo = Repository(db_path)
    await repo.initialize()

    if reset:
        print("Clearing existing data...")
        await repo.clear_all_data()

    # Load seed data
    data_dir = backend_dir / "data"
    with open(data_dir / "seed_patients.json") as f:
        patients_data = json.load(f)
    with open(data_dir / "seed_appointments.json") as f:
        appointments_data = json.load(f)

    # Load clinic data to get branch_id from doctor_id
    with open(data_dir / "clinic.json") as f:
        clinic_data = json.load(f)
    doctor_to_branch = {doc["id"]: doc["branch"] for doc in clinic_data["doctors"]}

    # Insert patients and family members
    print(f"Seeding {len(patients_data)} patients...")
    for patient in patients_data:
        surname_zh = _extract_surname_zh(patient.get("name_zh"))
        surname_en = _extract_surname_en(patient.get("name_en"))

        await repo.insert_patient(
            patient_id=patient["patient_id"],
            phone=patient["phone"],
            name_zh=patient.get("name_zh"),
            name_en=patient.get("name_en"),
            surname_zh=surname_zh,
            surname_en=surname_en,
            preferred_call=patient.get("preferred_call"),
            spelling_note=patient.get("spelling_note"),
            reading_aliases=patient.get("reading_aliases", {}),
            lang_pref=patient.get("lang_pref"),
            consent_memory=patient.get("consent_memory", False),
            created_at=datetime.now().isoformat(),
        )

        # Insert family members
        for member in patient.get("family", []):
            await repo.insert_family_member(
                member_id=member["member_id"],
                patient_id=patient["patient_id"],
                relation=member["relation"],
                name_zh=member.get("name_zh"),
                name_en=member.get("name_en"),
                spelling_note=member.get("spelling_note"),
                reading_aliases=member.get("reading_aliases", {}),
                proxy_confirmed_at=member.get("proxy_confirmed_at"),
                created_at=datetime.now().isoformat(),
            )

    # Insert appointments
    print(f"Seeding {len(appointments_data)} appointments...")
    for appt in appointments_data:
        # Resolve branch_id from doctor_id
        doctor_id = appt["doctor_id"]
        branch_id = doctor_to_branch.get(doctor_id)
        if not branch_id:
            print(f"Warning: Unknown doctor_id '{doctor_id}', skipping appointment {appt['ref']}")
            continue

        await repo.insert_appointment(
            ref=appt["ref"],
            doctor_id=doctor_id,
            branch_id=branch_id,
            service_id=appt["service_id"],
            start=appt["start"],
            patient_name=appt["patient_name"],
            phone=appt["phone"],
            patient_id=appt.get("patient_id"),
            relation=appt.get("relation"),
            status="booked",
            created_by="seed",
            created_at=datetime.now().isoformat(),
        )

    print("✓ Seed complete")
    await repo.close()


def main():
    parser = argparse.ArgumentParser(description="Seed the database with demo data")
    parser.add_argument("--reset", action="store_true", help="Clear existing data before seeding")
    parser.add_argument("--db", type=str, default="data/voicedesk.db", help="Database path")
    args = parser.parse_args()

    db_path = backend_dir / args.db
    asyncio.run(seed_database(db_path, reset=args.reset))


if __name__ == "__main__":
    main()
