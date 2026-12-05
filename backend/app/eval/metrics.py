"""Aggregate eval summaries per §16.6."""
from __future__ import annotations

from collections import defaultdict


def summarize(results: list[dict]) -> dict:
    """Build summary block from per-case results."""
    total = len(results)
    passed = sum(1 for r in results if r.get("passed"))
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})

    for r in results:
        cat = r.get("category") or "unknown"
        by_category[cat]["total"] += 1
        if r.get("passed"):
            by_category[cat]["passed"] += 1

    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "by_category": dict(by_category),
    }