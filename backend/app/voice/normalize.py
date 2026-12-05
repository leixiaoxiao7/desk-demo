"""Transcript normalization utilities.

Normalizes ASR transcripts and extracts entities (phone numbers, reference codes).
See TECH_PLAN §6.4 L3.
"""
from __future__ import annotations

import re
import unicodedata


def normalize_transcript(text: str) -> str:
    """Normalize transcript using NFKC and whitespace cleanup.

    - NFKC: full-width to half-width conversion
    - Merge multiple whitespace into single space
    - Strip leading/trailing whitespace
    - Does NOT change character choice or perform traditional/simplified conversion

    Used for display and entity extraction. Original transcript shown to user.
    """
    # NFKC normalization: compatibility decomposition + canonical composition
    normalized = unicodedata.normalize("NFKC", text)
    # Collapse whitespace
    normalized = re.sub(r"\s+", " ", normalized)
    # Strip edges
    return normalized.strip()


# Chinese digit mappings for phone/ref extraction
CN_DIGITS = {
    "零": "0",
    "〇": "0",
    "一": "1",
    "幺": "1",
    "二": "2",
    "兩": "2",
    "两": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
}


def to_digits(raw: str) -> str:
    """Convert Chinese digits to Arabic numerals and clean formatting.

    - Maps Chinese digits to 0-9
    - Removes spaces, hyphens, and common separators
    - Removes +852 and 852 prefixes (Hong Kong country code)

    Only called when extracting phone numbers or reference codes.
    """
    result = []
    for char in raw:
        if char in CN_DIGITS:
            result.append(CN_DIGITS[char])
        elif char.isdigit():
            result.append(char)
        # Skip spaces, hyphens, etc.

    digits = "".join(result)

    # Remove HK country code prefixes
    if digits.startswith("+852"):
        digits = digits[4:]
    elif digits.startswith("852"):
        digits = digits[3:]

    return digits


def normalize_phone(raw: str) -> str | None:
    """Extract and validate 8-digit HK phone number.

    Returns:
        8-digit phone starting with 2-9, or None if invalid

    Format: ^[2-9]\\d{7}$
    """
    digits = to_digits(raw)
    # HK mobile/landline: 8 digits, first digit 2-9
    if re.fullmatch(r"[2-9]\d{7}", digits):
        return digits
    return None


def normalize_ref(raw: str) -> str | None:
    """Extract and validate 6-digit appointment reference.

    Returns:
        6-digit reference code, or None if invalid

    Format: ^\\d{6}$
    """
    digits = to_digits(raw)
    if re.fullmatch(r"\d{6}", digits):
        return digits
    return None
