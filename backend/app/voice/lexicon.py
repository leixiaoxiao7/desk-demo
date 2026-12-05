"""Pronunciation lexicon for TTS.

Maps display text to spoken text using homophone substitution.
See TECH_PLAN §6.6.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from app.protocol.events import Lang

if TYPE_CHECKING:
    from typing import Protocol

    class Clinic(Protocol):
        """Clinic with doctor TTS aliases."""

        def tts_aliases(self, lang: Lang) -> dict[str, str]:
            """Return TTS pronunciation aliases for doctors."""
            ...

    class PatientContext(Protocol):
        """Patient with confirmed reading aliases."""

        def reading_aliases(self, lang: Lang) -> dict[str, str]:
            """Return reading aliases for self and family names."""
            ...


class Lexicon:
    """Pronunciation dictionary for TTS.

    Applies homophone substitutions to fix multi-tone surname pronunciation.
    Only substitutes complete names, not individual characters (避免误伤).

    Example: {"曾家明": "增家明"} makes TTS read 曾 as zēng, not céng.
    But "曾經" (ever/once) is left unchanged.
    """

    def __init__(self, entries: dict[Lang, dict[str, str]]) -> None:
        """Initialize lexicon with language-specific entries.

        Args:
            entries: {lang: {display_text: spoken_text}}
        """
        self._entries = entries

    @classmethod
    def build(
        cls, clinic: Clinic, patient: PatientContext | None
    ) -> "Lexicon":
        """Build lexicon from clinic and patient data.

        Args:
            clinic: Clinic with doctor TTS aliases
            patient: Patient context (None if not identified)

        Returns:
            Lexicon with static (clinic) and session (patient) entries

        Static entries: doctor tts_alias from clinic.json
        Session entries: reading_aliases from confirmed profile
        """
        entries: dict[Lang, dict[str, str]] = {
            "yue": {},
            "en": {},
            "zh": {},
        }

        # Add static clinic entries
        for lang in ["yue", "en", "zh"]:
            entries[lang].update(clinic.tts_aliases(lang))

        # Add patient-specific entries
        if patient:
            reading_aliases = getattr(patient, "reading_aliases", None)
            if callable(reading_aliases):
                # Patients exposing reading_aliases(lang) directly
                for lang in ["yue", "en", "zh"]:
                    entries[lang].update(reading_aliases(lang))
            elif hasattr(patient, "lexicon_entries"):
                # PatientContext: ready-made {display: spoken} name entries
                patient_entries = patient.lexicon_entries()
                for lang in ["yue", "zh"]:
                    entries[lang].update(patient_entries)

        return cls(entries)

    def apply(self, text: str, lang: Lang) -> str:
        """Apply lexicon substitutions to text.

        Longest matches first to handle multi-character names correctly.
        Only affects spoken text, not display text.

        Args:
            text: Display text
            lang: Target language

        Returns:
            Text with pronunciation substitutions
        """
        lang_entries = self._entries.get(lang, {})
        if not lang_entries:
            return text

        # Sort by length descending to match longest first
        sorted_keys = sorted(lang_entries.keys(), key=len, reverse=True)

        result = text
        for key in sorted_keys:
            if key in result:
                result = result.replace(key, lang_entries[key])

        return result
