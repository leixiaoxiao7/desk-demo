"""Name resolution from spoken explanations."""
from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.protocol.errors import DomainError, ErrorCode

# Common surnames in Traditional and Simplified Chinese, including HK common ones
COMMON_SURNAMES = (
    "陳陈張张李王劉刘楊杨黃黄吳吴趙赵周徐孫孙馬马朱胡郭林何高梁鄭郑羅罗宋謝谢唐韓韩曹許许"
    "鄧邓蕭萧馮冯曾程蔡彭潘袁於于董余蘇苏葉叶魏呂吕蔣蒋田杜丁沈姜范江傅鍾钟盧卢汪戴崔任"
    "陸陆廖姚方金邱秋夏譚谭韋韦賈贾鄒邹石熊孟秦閻阎薛侯雷白龍龙段郝孔邵史毛常萬万顧顾賴赖"
    "武康賀贺嚴严尹錢钱施牛洪龔龚區区麥麦冼岑温植甘歐欧區区"
)

# Lazy-loaded Unihan reading data
_UNIHAN_READINGS: dict | None = None


def _load_unihan_readings() -> dict:
    """Load Unihan reading alignment data from data/unihan_readings.json.

    Returns empty dict if file missing (feature silently skipped).
    Caches result.
    """
    global _UNIHAN_READINGS
    if _UNIHAN_READINGS is not None:
        return _UNIHAN_READINGS

    try:
        unihan_path = Path(__file__).parent.parent.parent / "data" / "unihan_readings.json"
        with open(unihan_path, "r", encoding="utf-8") as f:
            _UNIHAN_READINGS = json.load(f)
        return _UNIHAN_READINGS
    except (FileNotFoundError, json.JSONDecodeError):
        # File missing or corrupt: skip feature silently
        _UNIHAN_READINGS = {}
        return _UNIHAN_READINGS

# NATO phonetic alphabet
NATO_ALPHABET = {
    "alpha": "A", "bravo": "B", "charlie": "C", "delta": "D", "echo": "E",
    "foxtrot": "F", "golf": "G", "hotel": "H", "india": "I", "juliet": "J",
    "kilo": "K", "lima": "L", "mike": "M", "november": "N", "oscar": "O",
    "papa": "P", "quebec": "Q", "romeo": "R", "sierra": "S", "tango": "T",
    "uniform": "U", "victor": "V", "whiskey": "W", "xray": "X", "yankee": "Y",
    "zulu": "Z"
}


class NameResolution(BaseModel):
    """Result of name resolution."""
    name: str | None = None
    name_en: str | None = None
    spelling_note: str | None = None
    reading_aliases: dict[str, str] = {}
    methods: list[Literal["heard", "word_hint", "split_table", "letters", "reading", "surname_rule"]] = []
    changed_from_heard: bool = False


def _load_splits() -> dict[str, str]:
    """Load surname splits from JSON file."""
    backend_dir = Path(__file__).parent.parent.parent
    path = backend_dir / "data" / "surname_splits.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# Longer titles first so "Mrs" is not eaten by "Mr" and "Miss" is not eaten by "Ms".
_TITLES = sorted(
    ["小姐", "先生", "太太", "女士", "醫生", "医生", "Miss", "Mrs", "Mr", "Ms", "Dr"],
    key=len,
    reverse=True,
)


def _strip_titles(text: str | None) -> str:
    """Remove honorifics from the start or end of a name (§9.3)."""
    if not text:
        return ""

    changed = True
    while changed:
        changed = False
        current = text.strip()
        folded = current.casefold()
        for title in _TITLES:
            title_folded = title.casefold()
            latin = title.isascii()
            if folded.startswith(title_folded):
                rest = current[len(title):]
                if not latin or rest == "" or rest[0] in " .":
                    text = rest
                    changed = True
                    break
            if folded.endswith(title_folded):
                rest = current[:-len(title)]
                if not latin or rest == "" or rest[-1] in " .":
                    text = rest
                    changed = True
                    break
    return text.strip(" .")


def _normalize_text(text: str) -> str:
    """Normalize text: remove whitespace and punctuation."""
    # Remove whitespace
    text = "".join(text.split())
    # Remove common punctuation
    for char in "，。！？、：；""''（）《》【】,.!?;:\"'()[]":
        text = text.replace(char, "")
    return text


def _extract_chinese_chars(text: str) -> list[str]:
    """Extract Chinese characters from text, maintaining order but removing duplicates."""
    seen = set()
    result = []
    for char in text:
        if '一' <= char <= '鿿' and char not in seen:
            seen.add(char)
            result.append(char)
    return result


def _extract_word_hints(explanation: str | None, heard_chars: set[str]) -> tuple[list[str], list[tuple[int, str]]]:
    """Extract word hints from explanation.

    Returns:
        (hints, notes_with_pos) - hints are the extracted characters, notes are (position, fragment) tuples
    """
    if not explanation:
        return [], []

    # Pattern: word (2-4 chars) + 嘅/的/之 + single char
    # The char must be in the word
    pattern = r'([一-鿿]{2,4})[嘅的之]([一-鿿])'

    hints = []
    notes = []

    for match in re.finditer(pattern, explanation):
        word = match.group(1)
        char = match.group(2)

        if char in word:
            hints.append(char)
            notes.append((match.start(), match.group(0)))

    return hints, notes


def _extract_split_hints(explanation: str | None, splits: dict[str, str]) -> tuple[str | None, tuple[int, str] | None]:
    """Extract surname from split table.

    Returns:
        (surname_hint, note_with_pos) - surname from splits, and (position, pattern) tuple
    """
    if not explanation:
        return None, None

    # Sort keys by length (longest first) to match longer patterns first
    sorted_keys = sorted(splits.keys(), key=len, reverse=True)

    for key in sorted_keys:
        pos = explanation.find(key)
        if pos >= 0:
            return splits[key], (pos, key)

    return None, None


def _extract_letters(explanation: str | None, name_en: str | None) -> tuple[str | None, str | None]:
    """Extract English name from letter spelling.

    Returns:
        (spelled_name, note) - the spelled out name and the explanation
    """
    if not explanation:
        return None, None

    # Normalize explanation
    text = explanation.lower()

    # Extract letters in order by parsing through the text
    letters = []

    # Strategy: Find all letter mentions in order, handling special patterns
    # Track ranges that have been consumed
    consumed_ranges = []

    def is_consumed(pos):
        """Check if position is within a consumed range."""
        for start, end in consumed_ranges:
            if start <= pos < end:
                return True
        return False

    # First pass: Mark positions of "double X" patterns
    for match in re.finditer(r'double\s+([a-z])', text):
        pos = match.start()
        end = match.end()
        consumed_ranges.append((pos, end))
        letter = match.group(1).upper()
        letters.append((pos, letter))
        letters.append((pos, letter))  # Add twice for "double"

    # Second pass: Find "X for Y" or "X as in Y" patterns
    for match in re.finditer(r'\b([a-z])\s+(?:for|as\s+in)\s+(\w+)', text):
        pos = match.start()
        end = match.end()
        if not is_consumed(pos):
            consumed_ranges.append((pos, end))
            letter = match.group(1).upper()
            letters.append((pos, letter))

    # Third pass: Find NATO alphabet words
    for nato, letter in NATO_ALPHABET.items():
        for match in re.finditer(r'\b' + nato + r'\b', text):
            pos = match.start()
            end = match.end()
            if not is_consumed(pos):
                consumed_ranges.append((pos, end))
                letters.append((pos, letter))

    # Fourth pass: Find individual letters (space or comma separated)
    for match in re.finditer(r'\b([a-z])\b', text):
        pos = match.start()
        end = match.end()
        # Check if this position is not already covered
        if not is_consumed(pos):
            # Also check it's not part of a word (should be standalone or comma-separated)
            before_ok = pos == 0 or text[pos-1] in ' ,\t\n'
            after_ok = end >= len(text) or text[end] in ' ,\t\n'
            if before_ok and after_ok:
                letter = match.group(1).upper()
                letters.append((pos, letter))
                consumed_ranges.append((pos, end))

    if not letters:
        return None, None

    # Sort by position and extract just the letters
    letters.sort(key=lambda x: x[0])
    letter_list = [l[1] for l in letters]

    spelled_name = "".join(letter_list)

    # Format note: K-E-L-L-Y for display
    note = "-".join(letter_list)

    return spelled_name, note


def _extract_reading(explanation: str | None, reading_explanation: str | None,
                     heard: str) -> tuple[dict[str, str], str | None]:
    """Extract reading aliases (homophone replacements).

    Returns:
        (aliases, note) - dict of char->replacement and explanation fragment
    """
    # Combine both explanation sources
    full_text = ""
    if explanation:
        full_text += explanation
    if reading_explanation:
        full_text += " " + reading_explanation

    if not full_text:
        return {}, None

    aliases = {}
    notes = []

    # Pattern: 讀/读/唸/念 + optional 做/作/成 + 引号 + 汉字
    # Also: "pronounced like X"

    # Chinese pattern
    pattern1 = r'[讀读唸念](?:[做作成])?\s?[「『"\']?([一-鿿])[」』"\']?'
    for match in re.finditer(pattern1, full_text):
        replacement = match.group(1)

        # Find target: closest preceding Chinese char that's in heard
        pos = match.start()
        target = None

        # Search backwards for a Chinese char in heard
        for i in range(pos - 1, -1, -1):
            char = full_text[i]
            if '一' <= char <= '鿿' and char in heard:
                target = char
                break

        # If no target found, use first char of heard (surname)
        if not target and heard:
            chinese_chars = [c for c in heard if '一' <= c <= '鿿']
            if chinese_chars:
                target = chinese_chars[0]

        if target:
            aliases[target] = replacement
            notes.append(match.group(0))

    # English pattern: "pronounced like X"
    pattern2 = r'pronounced\s+like\s+([一-鿿])'
    for match in re.finditer(pattern2, full_text):
        replacement = match.group(1)
        # Same logic to find target
        pos = match.start()
        target = None
        for i in range(pos - 1, -1, -1):
            char = full_text[i]
            if '一' <= char <= '鿿' and char in heard:
                target = char
                break
        if not target and heard:
            chinese_chars = [c for c in heard if '一' <= c <= '鿿']
            if chinese_chars:
                target = chinese_chars[0]
        if target:
            aliases[target] = replacement
            notes.append(match.group(0))

    # Check for reading without homophone (e.g., "读 zēng")
    # Pattern: 讀/读 + pinyin/romanization but no Chinese char
    if re.search(r'[讀读唸念](?:[做作成])?\s+[a-zA-Zāēīōūǖáéíóúǘǎěǐǒǔǚàèìòùǜ]+', full_text):
        # Check if we didn't extract any Chinese char after the keyword
        if not aliases:
            raise DomainError(
                ErrorCode.NAME_SPELLING_UNCLEAR,
                hint="ask_homophone",
                message="Reading explanation without homophone character"
            )

    if not aliases:
        return {}, None

    return aliases, " ".join(notes)


def resolve_name(
    name_heard: str,
    spelling_explanation: str | None,
    reading_explanation: str | None,
    name_en: str | None,
    splits: dict[str, str] | None = None
) -> NameResolution:
    """Resolve name from heard text and explanations.

    Args:
        name_heard: What was heard/transcribed
        spelling_explanation: Explanation of spelling (word hints, splits, letters)
        reading_explanation: Explanation of pronunciation
        name_en: English name if provided
        splits: Surname split table (loads from file if None)

    Returns:
        NameResolution with resolved name

    Raises:
        DomainError: NAME_SPELLING_UNCLEAR or NAME_INVALID
    """
    if splits is None:
        splits = _load_splits()

    # Step 0: Strip titles and normalize
    heard = _strip_titles(name_heard)
    heard = _normalize_text(heard)

    # Extract distinct Chinese characters
    distinct = _extract_chinese_chars(heard)
    heard_chars = set(distinct)

    # Initialize result
    result = NameResolution()
    methods = []
    notes_with_pos = []  # List of (position, text) tuples

    # Extract all hints
    word_hints, word_notes = _extract_word_hints(spelling_explanation, heard_chars)
    surname_hint, surname_note = _extract_split_hints(spelling_explanation, splits)
    letters_name, letters_note = _extract_letters(spelling_explanation, name_en)
    reading_aliases, reading_note = _extract_reading(
        spelling_explanation, reading_explanation, heard
    )

    # Track which chars are confirmed
    confirmed = set()
    mapping = {}

    # Step 1: Surname hint. A matching split is still part of the readback note.
    if surname_note:
        notes_with_pos.append(surname_note)
    if surname_hint and distinct:
        methods.append("split_table")
        if distinct[0] != surname_hint:
            mapping[distinct[0]] = surname_hint
            confirmed.add(distinct[0])

    # Step 2: Word hints that match heard chars
    for hint in word_hints:
        if hint in heard_chars:
            confirmed.add(hint)
            methods.append("word_hint")

    # Add notes for word hints
    notes_with_pos.extend(word_notes)

    # Step 3: Remaining word hints and unconfirmed chars
    rem = [h for h in word_hints if h not in heard_chars]
    unc = [c for c in distinct if c not in confirmed]

    # Step 3a: Reading alignment (before 3c/3d rules)
    # Try to map unconfirmed heard chars to candidates via tone-stripped readings
    if rem and unc and len(rem) != len(unc):
        unihan = _load_unihan_readings()
        if unihan:
            # Try to align heard chars to remaining hints by reading
            reading_mapping = {}
            for heard_char in unc:
                if heard_char not in unihan:
                    continue
                heard_readings = set(unihan[heard_char].get("mandarin", []) + unihan[heard_char].get("cantonese", []))

                for hint_char in rem:
                    if hint_char in reading_mapping.values():
                        continue  # Already mapped
                    if hint_char not in unihan:
                        continue
                    hint_readings = set(unihan[hint_char].get("mandarin", []) + unihan[hint_char].get("cantonese", []))

                    # Check if any reading matches
                    if heard_readings & hint_readings:
                        reading_mapping[heard_char] = hint_char
                        break

            # Apply reading mappings
            if reading_mapping:
                for heard_char, hint_char in reading_mapping.items():
                    mapping[heard_char] = hint_char
                    if heard_char in unc:
                        unc.remove(heard_char)
                    if hint_char in rem:
                        rem.remove(hint_char)
                methods.append("reading_alignment")
                result.changed_from_heard = True

    # Step 3c/3d: Original rules
    if rem:
        if len(rem) == len(unc):
            # Map in order
            for i, char in enumerate(unc):
                mapping[char] = rem[i]
            methods.append("word_hint")
        elif (len(rem) == len(unc) - 1 and
              unc and unc[0] == distinct[0] and
              distinct[0] in COMMON_SURNAMES):
            # Surname rule: skip surname, map rest
            for i, char in enumerate(unc[1:]):
                mapping[char] = rem[i]
            methods.append("surname_rule")
        else:
            # Ambiguous
            raise DomainError(
                ErrorCode.NAME_SPELLING_UNCLEAR,
                hint="ask_each_char",
                message="Unclear which character each explanation refers to"
            )

    # Step 4: Apply mapping to get final name
    if mapping:
        result.changed_from_heard = True
        name = ""
        for char in heard:
            if '一' <= char <= '鿿':
                name += mapping.get(char, char)
            # Drop non-Chinese chars
    else:
        name = "".join(char for char in heard if '一' <= char <= '鿿')

    # Step 5: Handle English name with letters
    if letters_name:
        methods.append("letters")
        result.changed_from_heard = True

        if name_en:
            # Find most similar word in name_en and replace it
            words = name_en.split()
            best_match = None
            best_ratio = 0.5

            for i, word in enumerate(words):
                ratio = SequenceMatcher(None, letters_name.lower(), word.lower()).ratio()
                if ratio >= best_ratio:
                    best_ratio = ratio
                    best_match = i

            if best_match is not None:
                words[best_match] = letters_name.capitalize()
                result.name_en = " ".join(words)
            else:
                result.name_en = name_en
        else:
            result.name_en = letters_name.capitalize()

        if letters_note:
            # Letters note doesn't have a position in the Chinese explanation
            # Just append it
            pass
    elif name_en:
        result.name_en = _strip_titles(name_en) or name_en

    # Step 6: Validation
    # Chinese name: 1-6 characters
    if name:
        if not (1 <= len(name) <= 6):
            raise DomainError(
                ErrorCode.NAME_INVALID,
                message=f"Chinese name must be 1-6 characters, got {len(name)}"
            )
        result.name = name

    # English name: pattern check
    if result.name_en:
        if not re.match(r'^[A-Za-z][A-Za-z\' \-]{0,39}$', result.name_en):
            raise DomainError(
                ErrorCode.NAME_INVALID,
                message="English name format invalid"
            )

    # At least one name required
    if not result.name and not result.name_en:
        raise DomainError(
            ErrorCode.NAME_INVALID,
            message="No valid name found"
        )

    # Step 7: Build spelling note
    # Sort notes by position in original explanation
    if notes_with_pos:
        sorted_notes = sorted(notes_with_pos, key=lambda x: x[0])
        result.spelling_note = "，".join(note[1] for note in sorted_notes)

    # Add letters note if present
    if letters_note and letters_note not in [n[1] for n in notes_with_pos]:
        if result.spelling_note:
            result.spelling_note += "，" + letters_note
        else:
            result.spelling_note = letters_note

    # Add reading aliases
    if reading_aliases:
        result.reading_aliases = reading_aliases
        methods.append("reading")
        if reading_note:
            if result.spelling_note:
                result.spelling_note += "，" + reading_note
            else:
                result.spelling_note = reading_note

    # Set methods
    if not methods:
        methods.append("heard")
    result.methods = methods

    return result


# Bare kinship terms callers use instead of a name ("帮我外婆约"). A bare term
# is a relation reference, not a person's name: records named with one are
# placeholders that fold into the real-name member of the same relation.
# Grandparents/uncles/aunts have no dedicated Relation value, so they map to
# "other".
KINSHIP_TERMS: dict[str, str] = {
    "妈妈": "mother", "媽媽": "mother", "阿妈": "mother", "阿媽": "mother",
    "妈咪": "mother", "媽咪": "mother",
    "爸爸": "father", "阿爸": "father", "爹地": "father",
    "老公": "spouse", "老婆": "spouse", "先生": "spouse", "太太": "spouse",
    "儿子": "son", "兒子": "son", "仔仔": "son", "阿仔": "son",
    "女儿": "daughter", "女兒": "daughter", "囡囡": "daughter", "阿女": "daughter",
    "哥哥": "sibling", "姐姐": "sibling", "弟弟": "sibling", "妹妹": "sibling",
    "阿哥": "sibling", "阿姐": "sibling", "阿弟": "sibling", "阿妹": "sibling",
    "外公": "other", "外婆": "other", "公公": "other", "婆婆": "other",
    "爷爷": "other", "爺爺": "other", "奶奶": "other", "阿公": "other",
    "阿嫲": "other", "嫲嫲": "other", "姥爷": "other", "姥爺": "other", "姥姥": "other",
    "舅舅": "other", "舅父": "other", "舅母": "other",
    "姨妈": "other", "姨媽": "other", "姨姨": "other", "姑妈": "other", "姑媽": "other",
    "姑姑": "other", "姑姐": "other", "叔叔": "other", "伯伯": "other",
    "婶婶": "other", "嬸嬸": "other", "姨丈": "other",
}


def kinship_relation(name: str | None) -> str | None:
    """Return the relation implied by a bare kinship term, else None.

    Exact match only — "王阿姨" is a name, "外婆" is a placeholder.
    """
    if not name:
        return None
    return KINSHIP_TERMS.get(name.strip())
