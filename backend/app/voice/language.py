"""Language detection and reply language selection.

Detects user language from transcript and determines reply language with stickiness.
See TECH_PLAN §6.5.
"""
from __future__ import annotations

import re

from app.protocol.events import Lang, LangMode

# Cantonese-specific characters (not found in Mandarin)
YUE_MARKERS = set("嘅咗喺唔冇啲嚟佢哋乜嘢噉喎啱搵睇畀攞嗰嘞咩係")

# Cantonese-specific words
YUE_WORDS = (
    "係咪",
    "點樣",
    "幾時",
    "邊個",
    "邊度",
    "而家",
    "聽日",
    "琴日",
    "下晝",
    "晏晝",
    "唔該",
    "多謝",
)

# Traditional Chinese characters (not used in simplified)
TRAD_ONLY = set("這們個來時會說還沒對開點樣醫預約電話號碼過裡後")

# Simplified Chinese characters (not used in traditional)
SIMP_ONLY = set("这们个来时会说还没对开点样医预约电话号码过里后")


def detect_lang(text: str) -> Lang | None:
    """Detect language from text using character and word patterns.

    Returns:
        "yue" for Cantonese, "en" for English, "zh" for Mandarin, None if uncertain

    Algorithm:
    1. If Cantonese markers/words present → yue
    2. If only simplified chars → zh
    3. If traditional chars present → yue (most traditional text in HK is Cantonese)
    4. If more Latin words than CJK → en
    5. Otherwise → None (uncertain)
    """
    cjk_count = sum(1 for c in text if "一" <= c <= "鿿")
    latin_words = len(re.findall(r"[A-Za-z]+", text))

    # No CJK characters
    if cjk_count == 0:
        return "en" if latin_words else None

    # Cantonese markers or words
    if any(c in YUE_MARKERS for c in text) or any(w in text for w in YUE_WORDS):
        return "yue"

    # Check for simplified vs traditional
    has_simp = any(c in SIMP_ONLY for c in text)
    has_trad = any(c in TRAD_ONLY for c in text)

    if has_simp and not has_trad:
        return "zh"

    # Latin-heavy mixed-script text ("I want book 一個") → en
    if latin_words > cjk_count:
        return "en"

    if has_trad:
        return "yue"  # Traditional Chinese in HK context is usually Cantonese

    # Bare Chinese with no script evidence: HK context defaults to Cantonese
    return "yue"


def _has_cjk(text: str) -> bool:
    return any("一" <= c <= "鿿" for c in text)


def is_short(text: str) -> bool:
    """Check if text is too short for reliable language detection.

    Short utterances (< 4 CJK or < 3 Latin words) like "OK", "好", "yes"
    should not trigger reply language change.
    """
    cjk_count = sum(1 for c in text if "一" <= c <= "鿿")
    latin_words = len(re.findall(r"[A-Za-z]+", text))
    return cjk_count < 4 and latin_words < 3


def decide_langs(
    lang_mode: LangMode,
    asr_reported: Lang | None,
    text: str,
    prev_reply: Lang | None,
    lang_pref: Lang | None,
) -> tuple[Lang, Lang, bool]:
    """Determine user language and reply language with stickiness.

    Args:
        lang_mode: User's language mode selection
        asr_reported: Language reported by ASR provider (if any)
        text: Transcript text
        prev_reply: Reply language used in previous turn (for stickiness)
        lang_pref: Confirmed profile language preference

    Returns:
        (user_lang, reply_lang, conflict)
        - user_lang: Detected language this turn
        - reply_lang: Language to use for reply
        - conflict: True if ASR and heuristic disagree

    Stickiness rule: Short utterances don't change reply language.
    Spoken auto turns follow asr_reported. Typed turns (no ASR language)
    use heuristic > prev_reply > lang_pref > "yue".
    """
    # User explicitly selected a language
    if lang_mode != "auto":
        return lang_mode, lang_mode, False

    # Detect from text. Used for typed input, and only as a conflict flag
    # once the recognizer has reported a spoken language.
    heuristic = detect_lang(text)

    conflict = (
        asr_reported is not None
        and heuristic is not None
        and asr_reported != heuristic
    )

    # The recognizer heard the audio. Plain Mandarin has no Cantonese
    # particles, so the character heuristic must not override it.
    # Exception: the zh-HK/zh-CN recognizers transcribe English speech as
    # Latin text, so a transcript with no CJK at all is English.
    if asr_reported is not None:
        spoken = asr_reported
        if asr_reported != "en" and heuristic == "en" and not _has_cjk(text):
            spoken = "en"
        if is_short(text) and prev_reply:
            return spoken, prev_reply, conflict
        return spoken, spoken, conflict

    user = heuristic or prev_reply or lang_pref or "yue"

    # Short utterances: keep previous reply language (stickiness)
    if is_short(text) and prev_reply:
        return user, prev_reply, conflict

    return user, user, conflict
