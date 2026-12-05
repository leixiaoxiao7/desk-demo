"""Optional calibration helpers for eval (P1)."""
from __future__ import annotations


def embedding_threshold_hint(pass_rate: float) -> str:
    """Return a short note when router embedding margin may need tuning."""
    if pass_rate >= 0.85:
        return "ok"
    return "review ROUTER_EMBED_MIN / ROUTER_MARGIN if route failures cluster on embedding"