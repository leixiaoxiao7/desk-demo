"""Router threshold calibration using eval set.

Grid searches ROUTER_EMBED_MIN and ROUTER_MARGIN parameters against
routing-labeled cases to find optimal thresholds.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np


def embedding_threshold_hint(pass_rate: float) -> str:
    """Return a short note when router embedding margin may need tuning."""
    if pass_rate >= 0.85:
        return "ok"
    return "review ROUTER_EMBED_MIN / ROUTER_MARGIN if route failures cluster on embedding"


@dataclass
class CalibrationResult:
    """Single grid point result."""

    embed_min: float
    embed_margin: float
    correct: int
    total: int
    accuracy: float


def run_calibration(provider: str = "mock") -> list[CalibrationResult]:
    """Run calibration grid search.

    Args:
        provider: Provider mode ('mock' or 'real')

    Returns:
        List of CalibrationResult for each grid point, sorted by accuracy descending
    """
    # Setup paths
    root = Path(__file__).parent.parent.parent
    cases_file = root / "evalset" / "cases.jsonl"
    skills_dir = root / "skills"

    if not cases_file.exists():
        raise FileNotFoundError(f"Cases file not found: {cases_file}")
    if not skills_dir.exists():
        raise FileNotFoundError(f"Skills directory not found: {skills_dir}")

    # Load cases with expect.route
    cases = []
    with open(cases_file) as f:
        for line in f:
            if line.strip():
                data = json.loads(line)
                if "route" in data.get("expect", {}):
                    # Extract first user step text and expected route
                    steps = data.get("steps", [])
                    if steps and "user" in steps[0]:
                        cases.append({
                            "text": steps[0]["user"],
                            "expected_route": data["expect"]["route"],
                        })

    if not cases:
        raise ValueError("No cases with expect.route found")

    # Load skills
    from app.agent.skills import SkillRegistry

    skill_registry = SkillRegistry.load_from_dir(skills_dir)
    skills = skill_registry.all()

    # Create embedder
    from app.providers.factory import ProviderFactory
    from app.config import settings

    settings.provider_mode = provider
    factory = ProviderFactory(settings)
    embedder = factory.create_embedder()

    # Wrap in sync adapter (copy pattern from deps.py)
    class _SyncRouterEmbed:
        def __init__(self, embedder):
            self._embedder = embedder

        def embed(self, text: str):
            return self._embedder.embed_batch_sync([text])[0]

    sync_embedder = _SyncRouterEmbed(embedder)

    # Create trivial LLM for fallback (always returns clinic_faq)
    class _TrivialLLM:
        def complete_json(self, messages, schema, **kwargs):
            return {"skill": "clinic_faq"}

    trivial_llm = _TrivialLLM()

    # Grid search parameters
    embed_min_range = [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]
    embed_margin_range = [0.00, 0.05, 0.10, 0.15]

    results = []

    for embed_min in embed_min_range:
        for embed_margin in embed_margin_range:
            # Create router with current thresholds
            from app.agent.router import Router, RoutingContext

            router = Router(
                skills=skills,
                embedder=sync_embedder,
                llm=trivial_llm,
                embed_min=embed_min,
                embed_margin=embed_margin,
            )

            # Test on all cases
            correct = 0
            for case in cases:
                ctx = RoutingContext(
                    text=case["text"],
                    pending_action=None,
                    last_skill=None,
                    is_short=False,  # Don't trigger sticky for calibration
                )
                result = router.route(ctx)

                if result.skill == case["expected_route"]:
                    correct += 1

            accuracy = correct / len(cases) if cases else 0.0
            results.append(CalibrationResult(
                embed_min=embed_min,
                embed_margin=embed_margin,
                correct=correct,
                total=len(cases),
                accuracy=accuracy,
            ))

    # Sort by accuracy descending
    results.sort(key=lambda r: r.accuracy, reverse=True)

    return results


def print_calibration_results(results: list[CalibrationResult], baseline_accuracy: float | None = None):
    """Print calibration results as a table."""
    if not results:
        print("No calibration results")
        return

    best = results[0]

    # Print grid table
    print("\n" + "=" * 70)
    print("ROUTER THRESHOLD CALIBRATION")
    print("=" * 70)
    print(f"{'EMBED_MIN':<12} {'MARGIN':<10} {'Correct':<10} {'Total':<10} {'Accuracy':<10}")
    print("-" * 70)

    for r in results:
        marker = " ★" if r == best else ""
        print(f"{r.embed_min:<12.2f} {r.embed_margin:<10.2f} {r.correct:<10} {r.total:<10} {r.accuracy:<10.1%}{marker}")

    print("=" * 70)

    # Print suggestion
    print(f"\n✓ Best configuration:")
    print(f"  ROUTER_EMBED_MIN={best.embed_min:.2f}")
    print(f"  ROUTER_MARGIN={best.embed_margin:.2f}")
    print(f"  Accuracy: {best.correct}/{best.total} ({best.accuracy:.1%})")

    if baseline_accuracy is not None:
        improvement = best.accuracy - baseline_accuracy
        print(f"  Baseline (0.55/0.05): {baseline_accuracy:.1%}")
        if improvement > 0:
            print(f"  Improvement: +{improvement:.1%}")
        elif improvement < 0:
            print(f"  Change: {improvement:.1%}")
        else:
            print(f"  No change from baseline")

    print(f"\nSuggested .env:")
    print(f"  ROUTER_EMBED_MIN={best.embed_min:.2f}")
    print(f"  ROUTER_MARGIN={best.embed_margin:.2f}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Calibrate router thresholds")
    parser.add_argument(
        "--provider",
        choices=["mock", "real"],
        default="mock",
        help="Provider mode (mock or real)",
    )

    args = parser.parse_args()

    # Run calibration
    results = run_calibration(provider=args.provider)

    # Find baseline (0.55, 0.05) for comparison
    baseline = next((r for r in results if r.embed_min == 0.55 and r.embed_margin == 0.05), None)
    baseline_accuracy = baseline.accuracy if baseline else None

    # Print results
    print_calibration_results(results, baseline_accuracy)

    return 0


if __name__ == "__main__":
    exit(main())
