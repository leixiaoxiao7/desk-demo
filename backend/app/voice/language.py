"""Language detection and reply language selection.

Detects user language from transcript and determines reply language with stickiness.
See TECH_PLAN §6.5.
"""
from __future__ import annotations

import re
from typing import Literal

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

# Mandarin grammar words that written Cantonese would not use
# (Cantonese writes 講/乜嘢/冇/係咪/點解/點樣/定係 instead).
# These signal Mandarin even when the script is Traditional — Azure's
# zh-HK recognizer often transcribes Mandarin speech in Traditional.
ZH_WORDS = (
    "什麼",
    "什么",
    "為什麼",
    "为什么",
    "怎麼",
    "怎么",
    "知道",
    "沒有",
    "没有",
    "是不是",
    "還是",
    "还是",
    "可以嗎",
    "可以吗",
    "說",
    "说",
    # Possessive 的 after a pronoun. Written Cantonese uses 嘅 (我嘅/你嘅/佢嘅),
    # so these are high-precision Mandarin markers even in Traditional script.
    "我的",
    "你的",
    "您的",
    "他的",
    "她的",
    # Spoken Cantonese is written 聽唔明/唔識/可唔可以/呢個/我哋, so these
    # only appear when the caller spoke Mandarin.
    "聽不懂",
    "听不懂",
    "不懂",
    "你能",
    "能不能",
    "這個",
    "他們",
    "我們",
    "你們",
)

# Traditional Chinese characters (not used in simplified)
TRAD_ONLY = set("這們個來時會說還沒對開點樣醫預約電話號碼過裡後")

# Simplified Chinese characters (not used in traditional)
SIMP_ONLY = set("这们个来时会说还没对开点样医预约电话号码过里后")

# Writing systems that are neither Han nor Latin. The desk speaks only
# Cantonese, Mandarin, and English, so these callers are answered in English.
OTHER_SCRIPT = re.compile(
    "["
    "\u3040-\u30ff"  # Japanese hiragana + katakana
    "\u1100-\u11ff"  # Hangul jamo
    "\uac00-\ud7af"  # Hangul syllables
    "\u0400-\u04ff"  # Cyrillic
    "\u0590-\u05ff"  # Hebrew
    "\u0600-\u06ff"  # Arabic
    "\u0900-\u097f"  # Devanagari
    "\u0e00-\u0e7f"  # Thai
    "]"
)


def detect_lang(text: str) -> Lang | None:
    """Detect language from text using character and word patterns.

    Returns:
        "yue" for Cantonese, "en" for English, "zh" for Mandarin, None if uncertain

    Algorithm:
    1. If a script the desk does not speak is present (kana, hangul, …) → en
    2. If Cantonese markers/words present → yue
    3. If only simplified chars → zh
    4. If traditional chars with Mandarin grammar words → zh
    5. If traditional chars present → yue (most traditional text in HK is Cantonese)
    6. If more Latin words than CJK → en
    7. Otherwise → None (uncertain)
    """
    # A language the desk does not speak (Japanese, Korean, Russian, …):
    # answer in English. Checked before the Han branches because Japanese
    # mixes kana with Han characters.
    if OTHER_SCRIPT.search(text):
        return "en"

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

    # Traditional script with Mandarin grammar words → Mandarin.
    # Written Cantonese would use 講/乜/冇/唔 instead of 說/什麼/沒有/是不是.
    if has_trad and any(w in text for w in ZH_WORDS):
        return "zh"

    if has_trad:
        return "yue"  # Traditional Chinese in HK context is usually Cantonese

    # Bare Chinese with no script evidence: default to Mandarin
    # (Mandarin is more common globally, and zh-CN ASR defaults to it)
    return "zh"


def _has_cjk(text: str) -> bool:
    return any("一" <= c <= "鿿" for c in text)


def has_yue_evidence(text: str) -> bool:
    """True when the text carries positive Cantonese evidence.

    Traditional script alone does not count: the zh-HK recognizer
    transcribes Mandarin speech in Traditional characters too.
    """
    return any(c in YUE_MARKERS for c in text) or any(w in text for w in YUE_WORDS)


def has_zh_evidence(text: str) -> bool:
    """True when the text carries positive Mandarin evidence."""
    return any(c in SIMP_ONLY for c in text) or any(w in text for w in ZH_WORDS)


def correct_asr_lang(
    asr_reported: Lang | None, text: str, prior_lang: Lang | None
) -> Lang | None:
    """Correct the recognizer's Chinese label using script evidence.

    The zh-HK and zh-CN recognizers both mislabel the other dialect, and
    zh-HK renders Mandarin speech in Traditional characters. So:

    1. Labelled Mandarin but Cantonese markers present → Cantonese.
    2. Labelled Cantonese but simplified chars or Mandarin grammar → Mandarin.
    3. Labelled as the dialect the conversation is *not* in, with no positive
       evidence for it → keep the conversation's language. Without this a
       single Traditional-rendered Mandarin turn flips the whole call.
    """
    if asr_reported not in ("yue", "zh") or not text:
        return asr_reported

    yue_evidence = has_yue_evidence(text)
    zh_evidence = has_zh_evidence(text)

    if asr_reported == "zh" and yue_evidence and not zh_evidence:
        return "yue"
    if asr_reported == "yue" and zh_evidence and not yue_evidence:
        return "zh"

    # No positive evidence for a switch: stay with the established language.
    if prior_lang in ("yue", "zh") and asr_reported != prior_lang:
        if asr_reported == "yue" and not yue_evidence:
            return prior_lang
        if asr_reported == "zh" and not zh_evidence:
            return prior_lang

    return asr_reported


def is_short(text: str) -> bool:
    """Check if text is too short for reliable language detection.

    Short utterances (< 4 CJK or < 3 Latin words) like "OK", "好", "yes"
    should not trigger reply language change.
    """
    cjk_count = sum(1 for c in text if "一" <= c <= "鿿")
    latin_words = len(re.findall(r"[A-Za-z]+", text))
    return cjk_count < 4 and latin_words < 3


# Language names a caller can use to ask the desk to switch languages.
_LANG_NOUNS: tuple[tuple[Lang, tuple[str, ...]], ...] = (
    ("zh", ("普通話", "普通话", "國語", "国语", "華語", "华语", "mandarin")),
    ("yue", ("廣東話", "广东话", "粵語", "粤语", "cantonese")),
    ("en", ("英文", "英語", "英语", "english")),
)
# Verbs that turn a language mention into a request addressed to the desk.
# A bare mention ("普通話好難") without one of these never switches.
_SWITCH_VERBS = (
    "用", "講", "讲", "說", "说", "回覆", "回复", "答", "轉", "转", "換", "换",
    "reply", "speak", "switch", "answer", "use", "talk",
)


def detect_switch_request(text: str) -> Lang | None:
    """Detect an explicit caller request to switch the reply language.

    "你可以用普通話回覆我嗎" → zh; "please speak English" → en;
    "可唔可以講廣東話" → yue. A language name alone, without a request
    verb, returns None so quotes and questions about languages do not
    switch anything.
    """
    lowered = text.lower()
    if not any(v in lowered for v in _SWITCH_VERBS):
        return None
    for lang, nouns in _LANG_NOUNS:
        if any(n.lower() in lowered for n in nouns):
            return lang
    return None


# ====================
# Spoken/typed action confirmation
# ====================

# The readback card says "press Confirm", but a voice caller answers in
# words. These phrases resolve a pending action without involving the LLM
# (which would otherwise claim the booking is done while nothing executes).
_CONFIRM_PHRASES = frozenset({
    "確認", "确认", "好", "好啊", "好的", "可以", "行", "冇問題", "冇问题",
    "沒問題", "没问题", "是", "是的", "係", "對", "对", "嗯",
    "ok", "okay", "yes", "yeah", "yep", "confirm", "sure",
})
_CANCEL_PHRASES = frozenset({
    "取消", "算了", "罷了", "罢了", "唔要", "不要", "不用", "唔使", "先唔要",
    "先不要", "唔住了", "cancel", "no", "nope",
})
# Sentence-final particles that do not change the answer ("好呀" → "好").
# 嗎/吗/呢 are deliberately excluded: "可以嗎？" is a question, not a yes.
_CONFIRM_PARTICLES = "呀啊啦嘞喎吧咯噃"


def detect_confirmation(text: str) -> Literal["confirm", "cancel"] | None:
    """Detect a spoken/typed answer to a pending confirmation card.

    Returns "confirm", "cancel", or None. Exact match only (after stripping
    punctuation and trailing particles), so requests that merely contain
    these words ("帮我确认一下时段", "確認醫生名先") never trigger it.
    """
    t = text.strip().strip(" 。，,.!?！？~～").casefold()
    while t and t[-1] in _CONFIRM_PARTICLES:
        t = t[:-1]
    if not t or len(t) > 8:
        return None
    if t in _CONFIRM_PHRASES:
        return "confirm"
    if t in _CANCEL_PHRASES:
        return "cancel"
    return None


def _switch_request_spoken_lang(
    requested: Lang, asr_reported: Lang | None, text: str
) -> Lang:
    """Language a switch request was spoken in (drives the transcript script).

    A Chinese request for Mandarin or Cantonese with no evidence for the
    other dialect was spoken in the dialect it asks for: a caller who says
    "我聽不懂廣東話" is not speaking Cantonese.
    """
    if not _has_cjk(text):
        return "en"
    if has_yue_evidence(text):
        return "yue"
    if has_zh_evidence(text):
        return "zh"
    if requested in ("yue", "zh"):
        return requested
    if asr_reported in ("yue", "zh"):
        return asr_reported
    return detect_lang(text) or "zh"


def decide_langs(
    lang_mode: LangMode,
    asr_reported: Lang | None,
    text: str,
    prev_reply: Lang | None,
    lang_pref: Lang | None,
    sticky_lang: Lang | None = None,
) -> tuple[Lang, Lang, bool]:
    """Determine user language and reply language with stickiness.

    Args:
        lang_mode: User's language mode selection
        asr_reported: Language reported by ASR provider (if any)
        text: Transcript text
        prev_reply: Reply language used in previous turn (for stickiness)
        lang_pref: Confirmed profile language preference
        sticky_lang: Language the caller explicitly asked for earlier in this
            session (via detect_switch_request). Forces reply_lang until
            another explicit switch request replaces it.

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

    # Explicit switch request ("你可以用普通話回覆我嗎") beats every
    # heuristic and the stickiness rules below: the caller just told the
    # desk which language to use.
    requested = detect_switch_request(text)
    if requested is not None:
        return _switch_request_spoken_lang(requested, asr_reported, text), requested, False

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
    # Exception 2: if ASR reports zh but heuristic detects Cantonese markers,
    # trust the markers (ASR may have selected wrong locale).
    if asr_reported is not None:
        spoken = asr_reported
        if asr_reported != "en" and heuristic == "en" and (
            not _has_cjk(text) or OTHER_SCRIPT.search(text)
        ):
            spoken = "en"
        # If ASR said Mandarin but Cantonese markers present, correct to
        # Cantonese. Require actual Cantonese markers — Traditional script
        # alone can be Mandarin transcribed by the zh-HK recognizer.
        if asr_reported == "zh" and heuristic == "yue" and has_yue_evidence(text):
            spoken = "yue"
        # Mirror correction: ASR said Cantonese but the script is clearly
        # Mandarin (simplified chars or Mandarin grammar words). The zh-HK
        # recognizer can win on accented Mandarin speech.
        if asr_reported == "yue" and heuristic == "zh" and has_zh_evidence(text):
            spoken = "zh"
        # Switching an established Mandarin/Cantonese conversation needs
        # positive evidence for the new dialect, not just Traditional script.
        spoken = correct_asr_lang(spoken, text, prev_reply) or spoken
        reply = prev_reply if (is_short(text) and prev_reply) else spoken
        # The caller's earlier explicit language request outranks per-turn
        # detection; only another explicit request (handled above) changes it.
        if sticky_lang is not None:
            reply = sticky_lang
        return spoken, reply, conflict

    user = heuristic or prev_reply or lang_pref or "yue"

    # Short utterances: keep previous reply language (stickiness)
    reply = prev_reply if (is_short(text) and prev_reply) else user
    if sticky_lang is not None:
        reply = sticky_lang
    return user, reply, conflict
