"""Build Unihan reading alignment data for name resolution (§9.3 P1).

Downloads Unihan_Readings.txt from Unicode.org and extracts tone-stripped
kMandarin and kCantonese readings per hanzi.

Output: backend/data/unihan_readings.json

If network unavailable, falls back to a built-in table covering common surnames
and given name chars, so the feature still works offline.
"""
import json
import logging
import re
import sys
from pathlib import Path
from urllib import request
from urllib.error import URLError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

UNIHAN_URL = "https://www.unicode.org/Public/UCD/latest/ucd/Unihan_Readings.txt"
OUTPUT_PATH = Path(__file__).parent.parent / "data" / "unihan_readings.json"

# Fallback table: common surnames and given name chars (covers offline operation)
FALLBACK_CHARS = {
    "曾": {"mandarin": ["ceng", "zeng"], "cantonese": ["cang", "zang"]},
    "張": {"mandarin": ["zhang"], "cantonese": ["zoeng"]},
    "章": {"mandarin": ["zhang"], "cantonese": ["zoeng"]},
    "區": {"mandarin": ["qu", "ou"], "cantonese": ["au"]},
    "冼": {"mandarin": ["xian"], "cantonese": ["sin"]},
    "陳": {"mandarin": ["chen"], "cantonese": ["can"]},
    "雷": {"mandarin": ["lei"], "cantonese": ["leoi"]},
    "瀟": {"mandarin": ["xiao"], "cantonese": ["siu"]},
    "華": {"mandarin": ["hua"], "cantonese": ["waa"]},
    "美": {"mandarin": ["mei"], "cantonese": ["mei"]},
    "增": {"mandarin": ["zeng"], "cantonese": ["zang"]},
    "先": {"mandarin": ["xian"], "cantonese": ["sin"]},
    "欣": {"mandarin": ["xin"], "cantonese": ["jan"]},
    "志": {"mandarin": ["zhi"], "cantonese": ["zi"]},
    "山": {"mandarin": ["shan"], "cantonese": ["saan"]},
    "黃": {"mandarin": ["huang"], "cantonese": ["wong"]},
    "李": {"mandarin": ["li"], "cantonese": ["lei"]},
    "劉": {"mandarin": ["liu"], "cantonese": ["lau"]},
    "梁": {"mandarin": ["liang"], "cantonese": ["loeng"]},
    "周": {"mandarin": ["zhou"], "cantonese": ["zau"]},
}


def strip_tone(pinyin: str) -> str:
    """Strip tone marks and digits from pinyin/jyutping."""
    # Remove digits
    s = re.sub(r"\d", "", pinyin)
    # Remove tone marks (ā ē ī ō ū ǖ á é í ó ú ǘ ǎ ě ǐ ǒ ǔ ǚ à è ì ò ù ǜ)
    tone_map = str.maketrans(
        "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ",
        "aaaaeeeeiiiiooooууууvvvv"
    )
    s = s.translate(tone_map)
    return s.strip().lower()


def parse_unihan_readings(text: str) -> dict:
    """Parse Unihan_Readings.txt and extract kMandarin/kCantonese.

    Returns: {char: {"mandarin": [...], "cantonese": [...]}}
    """
    data = {}

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        parts = line.split("\t")
        if len(parts) < 3:
            continue

        codepoint, field, value = parts[0], parts[1], parts[2]

        # Parse codepoint U+XXXX
        if not codepoint.startswith("U+"):
            continue
        try:
            char = chr(int(codepoint[2:], 16))
        except ValueError:
            continue

        # Only Chinese ideographs (CJK Unified Ideographs)
        if not ('一' <= char <= '鿿' or '㐀' <= char <= '䶿'):
            continue

        if char not in data:
            data[char] = {"mandarin": [], "cantonese": []}

        if field == "kMandarin":
            # kMandarin: space-separated pinyin (usually one reading)
            readings = [strip_tone(r) for r in value.split()]
            data[char]["mandarin"].extend(readings)

        elif field == "kCantonese":
            # kCantonese: space-separated jyutping
            readings = [strip_tone(r) for r in value.split()]
            data[char]["cantonese"].extend(readings)

    # Deduplicate
    for char in data:
        data[char]["mandarin"] = list(dict.fromkeys(data[char]["mandarin"]))
        data[char]["cantonese"] = list(dict.fromkeys(data[char]["cantonese"]))

    return data


def download_unihan() -> dict | None:
    """Download and parse Unihan_Readings.txt.

    Returns parsed data or None on failure.
    """
    try:
        logger.info(f"Downloading {UNIHAN_URL}")
        with request.urlopen(UNIHAN_URL, timeout=30) as response:
            text = response.read().decode("utf-8")
        logger.info(f"Downloaded {len(text)} bytes")
        return parse_unihan_readings(text)

    except (URLError, OSError) as e:
        logger.warning(f"Failed to download Unihan: {e}")
        return None


def main():
    """Build unihan_readings.json from Unicode or fallback."""
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Try downloading
    data = download_unihan()

    if data is None:
        # Fall back to built-in table
        logger.warning("Using fallback table (network unavailable)")
        data = FALLBACK_CHARS

    # Write JSON
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    logger.info(f"Wrote {len(data)} entries to {OUTPUT_PATH}")
    print(f"✓ Generated {OUTPUT_PATH} ({len(data)} characters)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
