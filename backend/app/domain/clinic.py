"""Clinic data model and loader."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Lang = Literal["yue", "en", "zh"]
PartOfDay = Literal["am", "pm"]


@dataclass(frozen=True)
class LocalizedName:
    """Trilingual name."""
    yue: str
    en: str
    zh: str


@dataclass(frozen=True)
class Group:
    """Medical group configuration."""
    id: str
    name: LocalizedName
    timezone: str
    slot_minutes: int
    booking_horizon_days: int
    min_lead_minutes: int
    cancel_cutoff_minutes: int
    sessions: dict[PartOfDay, tuple[str, str]]  # am/pm -> (start, end)
    opening: dict[str, list[PartOfDay]]  # mon/tue/... -> [am, pm]
    closed_dates: list[str]  # ISO dates


@dataclass(frozen=True)
class Branch:
    """Clinic branch."""
    id: str
    name: LocalizedName
    aliases: list[str]
    address: LocalizedName


@dataclass(frozen=True)
class Service:
    """Medical service."""
    id: str
    name: LocalizedName


@dataclass(frozen=True)
class Doctor:
    """Doctor profile."""
    id: str
    branch: str  # branch_id
    name: LocalizedName
    aliases: list[str]
    specialty: str
    languages: list[Lang]
    services: list[str]  # service_ids
    schedule: dict[str, list[PartOfDay]]  # mon/tue/... -> [am, pm]
    tts_alias: dict[Lang, dict[str, str]]  # lang -> {original: replacement}
    profile: dict[str, str] = field(default_factory=dict)  # lang -> bio (履历)


@dataclass(frozen=True)
class Clinic:
    """Complete clinic data."""
    group: Group
    branches: list[Branch]
    services: list[Service]
    doctors: list[Doctor]
    ambiguous_aliases: dict[str, list[str]]  # alias -> [doctor_ids]

    def get_doctor(self, doctor_id: str) -> Doctor | None:
        """Get doctor by id."""
        for d in self.doctors:
            if d.id == doctor_id:
                return d
        return None

    def tts_aliases(self, lang: Lang) -> dict[str, str]:
        """Aggregate all doctors' TTS alias maps for a language."""
        aliases: dict[str, str] = {}
        for d in self.doctors:
            aliases.update(d.tts_alias.get(lang, {}))
        return aliases

    def get_branch(self, branch_id: str) -> Branch | None:
        """Get branch by id."""
        for b in self.branches:
            if b.id == branch_id:
                return b
        return None

    def get_service(self, service_id: str) -> Service | None:
        """Get service by id."""
        for s in self.services:
            if s.id == service_id:
                return s
        return None

    def vocab(self) -> list[str]:
        """Return static vocabulary for ASR hints: doctor names, branch names, service names, group name."""
        words = []

        # Group name
        words.extend([self.group.name.yue, self.group.name.en, self.group.name.zh])

        # Doctors: all names and aliases
        for d in self.doctors:
            words.extend([d.name.yue, d.name.en, d.name.zh])
            words.extend(d.aliases)

        # Branches: all names and aliases
        for b in self.branches:
            words.extend([b.name.yue, b.name.en, b.name.zh])
            words.extend(b.aliases)

        # Services: all names
        for s in self.services:
            words.extend([s.name.yue, s.name.en, s.name.zh])

        return [w for w in words if w]


def load_clinic(path: Path | str | None = None) -> Clinic:
    """Load clinic data from JSON file.

    Args:
        path: Path to clinic.json. If None, uses backend/data/clinic.json.
    """
    if path is None:
        # Default path: backend/data/clinic.json
        backend_dir = Path(__file__).parent.parent.parent
        path = backend_dir / "data" / "clinic.json"

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Parse group
    g = data["group"]
    group = Group(
        id=g["id"],
        name=LocalizedName(**g["name"]),
        timezone=g["timezone"],
        slot_minutes=g["slot_minutes"],
        booking_horizon_days=g["booking_horizon_days"],
        min_lead_minutes=g["min_lead_minutes"],
        cancel_cutoff_minutes=g["cancel_cutoff_minutes"],
        sessions={
            "am": tuple(g["sessions"]["am"]),
            "pm": tuple(g["sessions"]["pm"]),
        },
        opening={k: v for k, v in g["opening"].items()},
        closed_dates=g["closed_dates"],
    )

    # Parse branches
    branches = [
        Branch(
            id=b["id"],
            name=LocalizedName(**b["name"]),
            aliases=b["aliases"],
            address=LocalizedName(**b["address"]),
        )
        for b in data["branches"]
    ]

    # Parse services
    services = [
        Service(id=s["id"], name=LocalizedName(**s["name"]))
        for s in data["services"]
    ]

    # Parse doctors
    doctors = [
        Doctor(
            id=d["id"],
            branch=d["branch"],
            name=LocalizedName(**d["name"]),
            aliases=d["aliases"],
            specialty=d["specialty"],
            languages=d["languages"],
            services=d["services"],
            schedule=d["schedule"],
            tts_alias=d["tts_alias"],
            profile=d.get("profile", {}),
        )
        for d in data["doctors"]
    ]

    return Clinic(
        group=group,
        branches=branches,
        services=services,
        doctors=doctors,
        ambiguous_aliases=data.get("ambiguous_aliases", {}),
    )
