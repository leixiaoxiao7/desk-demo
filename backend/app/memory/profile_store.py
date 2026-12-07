"""Profile store for confirmed patient data."""
import json
from typing import Literal

from pydantic import BaseModel

from app.domain.repo import Repository

Relation = Literal["mother", "father", "son", "daughter", "spouse", "sibling", "other"]
Lang = Literal["yue", "en", "zh"]


class FamilyMember(BaseModel):
    """Family member in confirmed profile."""

    member_id: str
    relation: Relation
    name_zh: str | None = None
    name_en: str | None = None
    spelling_note: str | None = None
    reading_aliases: dict[str, str] = {}
    proxy_confirmed_at: str | None = None
    relation_label: str | None = None  # 外公/外婆 … for relations the enum cannot express


class PatientContext(BaseModel):
    """Complete patient context with family members."""

    patient_id: str
    phone: str
    name_zh: str | None = None
    name_en: str | None = None
    preferred_call: str | None = None
    spelling_note: str | None = None
    reading_aliases: dict[str, str] = {}
    lang_pref: Lang | None = None
    consent_memory: bool = False
    family: list[FamilyMember] = []

    def facts(self) -> list[tuple[str, str]]:
        """Return ordered facts as (item_id, text) tuples.

        Order: name + spelling → preferred_call → phone last 4 → lang_pref → each family member.
        These are numbered P1, P2, P3... in load_context and recall_memory.
        """
        facts_list: list[tuple[str, str]] = []

        # Name with spelling
        if self.name_zh:
            if self.spelling_note:
                text = f"{self.name_zh}（{self.spelling_note}）"
            else:
                text = self.name_zh
            if self.name_en:
                text += f" / {self.name_en}"
            facts_list.append(("profile:name", text))

        # Preferred call
        if self.preferred_call:
            facts_list.append(("profile:preferred_call", f"稱呼：{self.preferred_call}"))

        # Phone last 4 digits
        phone_last4 = self.phone[-4:] if len(self.phone) >= 4 else self.phone
        facts_list.append(("profile:phone", f"電話尾號：{phone_last4}"))

        # Language preference
        if self.lang_pref:
            lang_names = {"yue": "粵語", "en": "English", "zh": "普通話"}
            lang_text = lang_names.get(self.lang_pref, self.lang_pref)
            facts_list.append(("profile:lang_pref", f"語言偏好：{lang_text}"))

        # Family members
        for member in self.family:
            relation_names = {
                "mother": "母親",
                "father": "父親",
                "son": "兒子",
                "daughter": "女兒",
                "spouse": "配偶",
                "sibling": "兄弟姐妹",
                "other": "家人",
            }
            relation_text = member.relation_label or relation_names.get(member.relation, member.relation)

            name_parts = []
            if member.name_zh:
                name_parts.append(member.name_zh)
            if member.name_en:
                name_parts.append(member.name_en)
            name_text = " / ".join(name_parts) if name_parts else "（未命名）"

            text = f"{relation_text}：{name_text}"
            if member.spelling_note:
                text += f"（{member.spelling_note}）"

            facts_list.append((f"family:{member.member_id}", text))

        return facts_list

    def hint_names(self) -> list[str]:
        """Return names for ASR phrase hints.

        Returns list of:
        - Patient's Chinese and English names
        - Patient's preferred_call
        - Each family member's Chinese and English names
        """
        hints = []

        if self.name_zh:
            hints.append(self.name_zh)
        if self.name_en:
            hints.append(self.name_en)
        if self.preferred_call:
            hints.append(self.preferred_call)

        for member in self.family:
            if member.name_zh:
                hints.append(member.name_zh)
            if member.name_en:
                hints.append(member.name_en)

        return hints

    def lexicon_entries(self) -> dict[str, str]:
        """Return TTS pronunciation dictionary entries.

        Only generates entries for complete names with reading_aliases.
        Example: {"曾美華": "增美華"}
        """
        entries = {}

        # Patient's name
        if self.name_zh and self.reading_aliases:
            # Apply all reading aliases to the full name
            modified_name = self.name_zh
            for char, replacement in self.reading_aliases.items():
                modified_name = modified_name.replace(char, replacement)
            if modified_name != self.name_zh:
                entries[self.name_zh] = modified_name

        # Family members' names
        for member in self.family:
            if member.name_zh and member.reading_aliases:
                modified_name = member.name_zh
                for char, replacement in member.reading_aliases.items():
                    modified_name = modified_name.replace(char, replacement)
                if modified_name != member.name_zh:
                    entries[member.name_zh] = modified_name

        return entries

    def display_name(self) -> str:
        """Return display name for greetings."""
        if self.preferred_call:
            return self.preferred_call
        if self.name_zh:
            return self.name_zh
        if self.name_en:
            return self.name_en
        return "您"


class ProfileStore:
    """Store for confirmed patient profiles."""

    def __init__(self, repo: Repository):
        self.repo = repo

    async def get_context(self, patient_id: str) -> PatientContext | None:
        """Load patient record and family list.

        Args:
            patient_id: Patient ID to load

        Returns:
            PatientContext if found, None if not found
        """
        # Get patient record
        patient_row = await self.repo.execute(
            "SELECT * FROM patients WHERE patient_id = ?", (patient_id,), fetch_one=True
        )

        if not patient_row:
            return None

        # Get family members
        family_rows = await self.repo.execute(
            "SELECT * FROM family_members WHERE patient_id = ? ORDER BY created_at",
            (patient_id,),
            fetch_all=True,
        )

        family = [
            FamilyMember(
                member_id=row["member_id"],
                relation=row["relation"],
                name_zh=row["name_zh"],
                name_en=row["name_en"],
                spelling_note=row["spelling_note"],
                reading_aliases=json.loads(row["reading_aliases"]) if row["reading_aliases"] else {},
                proxy_confirmed_at=row["proxy_confirmed_at"],
                relation_label=row["relation_label"] if "relation_label" in row.keys() else None,
            )
            for row in family_rows
        ]

        return PatientContext(
            patient_id=patient_row["patient_id"],
            phone=patient_row["phone"],
            name_zh=patient_row["name_zh"],
            name_en=patient_row["name_en"],
            preferred_call=patient_row["preferred_call"],
            spelling_note=patient_row["spelling_note"],
            reading_aliases=json.loads(patient_row["reading_aliases"]) if patient_row["reading_aliases"] else {},
            lang_pref=patient_row["lang_pref"],
            consent_memory=bool(patient_row["consent_memory"]),
            family=family,
        )
