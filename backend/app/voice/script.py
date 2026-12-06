"""Display script normalization (Traditional vs Simplified) per reply language."""
from __future__ import annotations

from app.protocol.events import Lang
from app.voice._script_tables import (
    _SIMP_CHARS,
    _SIMP_KEYS,
    _TRAD_CHARS,
    _TRAD_VALS,
)
from app.voice.language import detect_lang

# Full-range single-char maps over U+4E00..U+9FFF, baked at build time.
# Ambiguous shared chars (了/面/只/系…) map to themselves; 台/云/干 are
# excluded from s2t and 钟 is pinned to 鐘 (分鐘 domain).
_T2S = str.maketrans(_TRAD_CHARS, _SIMP_CHARS)
_S2T = str.maketrans(_SIMP_KEYS, _TRAD_VALS)


def adjust_display_script(text: str, lang: Lang) -> str:
    """Map assistant display text to the script for the spoken language.

    - Mandarin (zh) → Simplified Chinese
    - Cantonese (yue) → Traditional Chinese
    - English (en) → unchanged

    Applies to every emitted sentence, regardless of content: whatever
    script the model/RAG produced is normalized at the display boundary.
    """
    if not text or lang == "en":
        return text
    if lang == "zh":
        return text.translate(_T2S)
    if lang == "yue":
        return text.translate(_S2T)
    return text


def transcript_display_text(
    text: str,
    lang_mode: str,
    asr_reported: Lang | None,
    last_user_lang: Lang | None,
) -> str:
    """Normalized display copy of a user transcript.

    The script follows the language the caller spoke: an explicit language
    mode wins; otherwise the (already corrected) ASR label; otherwise the
    character heuristic; otherwise the session's previous language. The
    raw transcript stays untouched for language detection and the LLM —
    only the displayed/stored copy passes through here.
    """
    if not text:
        return text
    if lang_mode != "auto":
        return adjust_display_script(text, lang_mode)
    lang = asr_reported or detect_lang(text) or last_user_lang or "yue"
    return adjust_display_script(text, lang)