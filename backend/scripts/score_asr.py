"""Recompute raw ASR accuracy (CER for yue/zh, WER for en) from an eval run.

The eval runner in ``app/eval/run.py`` scores *end-to-end behaviour* — did the
agent book the right slot, did it hand off, did it abstain. That is the number
that matters for the product, but it is far too forgiving to quote as "ASR
accuracy": a turn can be routed correctly even when characters in the
transcript are wrong. This script gives the second, harsher number.

The hard part is not Levenshtein, it is normalisation. Azure returns
inverse-text-normalised output: the caller says 九二三四五六七八 and the
transcript comes back as 92345678; 兩點半 comes back as 2點半; 第八 comes back
as 8th. Naively comparing characters against a reference written in Chinese
numerals scores those turns as total deletions, which is a measurement bug, not
an ASR failure. So both sides are folded identically before comparison:

  zh/yue  Chinese numerals -> Arabic digits (十二->12, 二十五->25, 兩->2)
  en      number words -> digits, ordinals -> 8th, "p m" -> "pm",
          consecutive digit tokens joined ("nine two three" -> "923")

Because the fold is symmetric, a word like 一起 folds on both sides and still
matches. Nothing here touches the network or the models.

Usage (from ``backend/``):

    .venv/bin/python scripts/score_asr.py evalset/results/audio_real_final.json
    .venv/bin/python scripts/score_asr.py evalset/results/audio_real_final.json -v

Output: pass rate against ``--threshold`` (default 0.15), broken down by
language and by case group, plus the worst five cases with both sides shown so
the failure mode is inspectable.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CJK = re.compile(r"[\u4e00-\u9fff]")
PUNCT = re.compile(r"[，。！？、；：「」『』（）《》…,\.!\?;:'\"()\[\]\-—·]")

CN_DIGIT = {"零": "0", "〇": "0", "一": "1", "二": "2", "兩": "2", "两": "2",
            "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}

EN_UNITS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
            "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
            "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
            "fourteen": "14", "fifteen": "15", "sixteen": "16",
            "seventeen": "17", "eighteen": "18", "nineteen": "19"}
EN_TENS = {"twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
           "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90"}
EN_ORDINAL = {"first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th",
              "fifth": "5th", "sixth": "6th", "seventh": "7th", "eighth": "8th",
              "ninth": "9th", "tenth": "10th", "eleventh": "11th",
              "twelfth": "12th"}


def fold_cn_numerals(text: str) -> str:
    """Rewrite Chinese numerals as Arabic digits on a best-effort basis.

    Only 十 needs real thought; 十二 is 12, 二十五 is 25, 二十 is 20, and a
    bare 十 is 10. Everything else is a straight character swap.
    """
    out: list[str] = []
    for i, ch in enumerate(text):
        if ch == "十":
            before = out[-1] if out else ""
            after = text[i + 1] if i + 1 < len(text) else ""
            before_digit = before.isdigit()
            after_is_cn = after in CN_DIGIT
            if before_digit and after_is_cn:
                continue              # 二十五 -> 2 + 5
            if not before_digit and after_is_cn:
                out.append("1")       # 十二 -> 1 + 2
                continue
            if before_digit:
                out.append("0")       # 二十 -> 2 + 0
                continue
            out.append("10")          # 十號 -> 10號
            continue
        out.append(CN_DIGIT.get(ch, ch))
    return "".join(out)


def normalise(text: str, lang: str) -> list[str]:
    """Turn a transcript into the unit sequence we score on."""
    if lang == "en":
        t = PUNCT.sub(" ", text.lower())
        tokens = [tok for tok in t.split() if tok]
        # ordinal + cardinal folding
        tokens = [EN_ORDINAL.get(tok, tok) for tok in tokens]
        tokens = [EN_UNITS.get(tok, tok) for tok in tokens]
        tokens = [EN_TENS.get(tok, tok) for tok in tokens]
        # "p m" / "a m" -> "pm" / "am"; also join any run of single letters,
        # which is how Azure spells out abbreviations.
        merged: list[str] = []
        i = 0
        while i < len(tokens):
            run = 0
            while i + run < len(tokens) and len(tokens[i + run]) == 1 and tokens[i + run].isalpha():
                run += 1
            if run >= 2:
                merged.append("".join(tokens[i:i + run]))
                i += run
            else:
                merged.append(tokens[i])
                i += 1
        # join consecutive digit tokens: "9 2 3" -> "923"
        joined: list[str] = []
        for tok in merged:
            if tok.isdigit() and joined and joined[-1].isdigit():
                joined[-1] += tok
            else:
                joined.append(tok)
        return joined

    t = PUNCT.sub("", text)
    t = fold_cn_numerals(t)
    # keep ideographs and digits, drop latin/punctuation
    return [ch for ch in t if CJK.match(ch) or ch.isdigit()]


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    """Levenshtein, iterative, two rows."""
    if not ref:
        return len(hyp)
    if not hyp:
        return len(ref)
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        cur = [i]
        for j, h in enumerate(hyp, start=1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def error_rate(ref: str, hyp: str, lang: str) -> float:
    r = normalise(ref, lang)
    h = normalise(hyp, lang)
    if not r:
        return 0.0 if not h else 1.0
    return min(1.0, edit_distance(r, h) / len(r))


def load_references(path: Path) -> dict[str, dict]:
    refs: dict[str, dict] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                case = json.loads(line)
                refs[case["id"]] = case
    return refs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("result", help="JSON produced by `app.eval.run --provider real`")
    ap.add_argument("--cases", default="evalset/audio_cases.jsonl")
    ap.add_argument("--threshold", type=float, default=0.15,
                    help="max acceptable error rate for a case to count as clean")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    payload = json.loads(Path(args.result).read_text(encoding="utf-8"))
    refs = load_references(Path(args.cases))

    rows = []
    for result in payload["results"]:
        case = refs.get(result["case_id"])
        if case is None:
            print(f"!! {result['case_id']} has no reference case", file=sys.stderr)
            continue
        lang = case["lang"]
        rate = error_rate(case["reference_text"], result.get("transcript") or "", lang)
        rows.append({"id": result["case_id"], "lang": lang,
                     "group": case.get("group", "-"), "rate": rate,
                     "ok": rate <= args.threshold,
                     "ref": case["reference_text"],
                     "hyp": result.get("transcript") or ""})

    total = len(rows)
    clean = sum(r["ok"] for r in rows)
    rates = sorted(r["rate"] for r in rows)
    median = rates[len(rates) // 2] if rates else 0.0

    print(f"run          : {Path(args.result).name}")
    print(f"cases        : {total}")
    print(f"clean (<= {args.threshold:.0%}): {clean}/{total} ({clean / total:.0%})")
    print(f"median error : {median:.3f}")
    print()

    def bucket(key: str) -> None:
        seen: dict[str, list[bool]] = {}
        for r in rows:
            seen.setdefault(r[key], []).append(r["ok"])
        print(f"by {key}:")
        for name in sorted(seen):
            hits = seen[name]
            print(f"  {name:<14} {sum(hits)}/{len(hits)}")
        print()

    bucket("lang")
    bucket("group")

    print("worst 5:")
    for r in sorted(rows, key=lambda x: -x["rate"])[:5]:
        print(f"  {r['id']:<10} {r['rate']:.3f}")
        print(f"     ref: {r['ref']}")
        print(f"     hyp: {r['hyp']}")

    if args.verbose:
        print("\nall cases:")
        for r in sorted(rows, key=lambda x: x["id"]):
            print(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['id']:<10} {r['rate']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())