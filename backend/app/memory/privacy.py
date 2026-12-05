"""Privacy filtering for memory storage."""
import re

MEDICAL_TERMS = (
    "痛",
    "發燒",
    "发烧",
    "咳",
    "藥",
    "药",
    "病",
    "診斷",
    "诊断",
    "血壓",
    "血压",
    "糖尿",
    "癌",
    "懷孕",
    "怀孕",
    "敏感",
    "過敏",
    "过敏",
    "症",
    "pain",
    "fever",
    "cough",
    "medicine",
    "medication",
    "diagnos",
    "pregnan",
    "blood pressure",
    "diabetes",
    "cancer",
    "allerg",
    "symptom",
)

HKID = re.compile(r"[A-Z]{1,2}\d{6}\(?[0-9A]\)?")
LONG_DIGITS = re.compile(r"\d{6,}")


def filter(text: str) -> str:
    """Filter text for memory storage.

    - Split by sentence boundaries (。！？!?；; and newline)
    - Drop sentences containing medical terms or HKID patterns
    - Replace 6+ digit numbers with [number]
    - Return remaining content

    Args:
        text: Input text to filter

    Returns:
        Filtered text, may be empty if everything was filtered out
    """
    if not text:
        return ""

    # Split by sentence boundaries (including English period)
    sentence_pattern = r"[。！？!?；;.\n]+"
    sentences = re.split(sentence_pattern, text)

    filtered_sentences = []

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        # Check for HKID pattern
        if HKID.search(sentence):
            continue

        # Check for medical terms
        if any(term in sentence.lower() for term in MEDICAL_TERMS):
            continue

        # Replace long digit sequences with [number]
        sentence = LONG_DIGITS.sub("[number]", sentence)

        filtered_sentences.append(sentence)

    return "。".join(filtered_sentences) if filtered_sentences else ""


def redact_pii(text: str) -> str:
    """Redact PII from text for trace storage.

    Replaces:
    - HKID patterns with [HKID]
    - 6+ digit numbers with [number]
    - Phone numbers (8 digits) with [phone]

    Args:
        text: Input text

    Returns:
        Redacted text
    """
    if not text:
        return ""

    # Redact HKID
    text = HKID.sub("[HKID]", text)

    # Redact phone numbers (8 consecutive digits)
    text = re.sub(r"\b\d{8}\b", "[phone]", text)

    # Redact other long numbers
    text = LONG_DIGITS.sub("[number]", text)

    return text

