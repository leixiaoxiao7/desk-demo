"""Unit tests for router threshold calibration."""
from __future__ import annotations

import pytest

from app.eval.calibrate import run_calibration, CalibrationResult


def test_calibration_grid_search():
    """Test that calibration runs and returns expected grid shape."""
    results = run_calibration(provider="mock")

    # Should have results for 7 embed_min values × 4 embed_margin values = 28 grid points
    assert len(results) == 28

    # All results should have the same total (number of cases with expect.route)
    totals = {r.total for r in results}
    assert len(totals) == 1  # All the same
    total = results[0].total
    assert total > 0  # At least some routing cases exist

    # Results should be sorted by accuracy descending
    accuracies = [r.accuracy for r in results]
    assert accuracies == sorted(accuracies, reverse=True)


def test_calibration_parameters():
    """Test that calibration covers expected parameter ranges."""
    results = run_calibration(provider="mock")

    # Check embed_min range
    embed_mins = {r.embed_min for r in results}
    assert embed_mins == {0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70}

    # Check embed_margin range
    embed_margins = {r.embed_margin for r in results}
    assert embed_margins == {0.00, 0.05, 0.10, 0.15}


def test_calibration_best_beats_baseline():
    """Test that best config achieves accuracy >= baseline (0.55/0.05)."""
    results = run_calibration(provider="mock")

    # Find baseline (current defaults)
    baseline = next((r for r in results if r.embed_min == 0.55 and r.embed_margin == 0.05), None)
    assert baseline is not None, "Baseline config (0.55/0.05) not in results"

    # Best result is first (sorted descending)
    best = results[0]

    # Best should be at least as good as baseline
    assert best.accuracy >= baseline.accuracy


def test_calibration_accuracy_bounds():
    """Test that accuracy values are in valid range."""
    results = run_calibration(provider="mock")

    for r in results:
        assert 0.0 <= r.accuracy <= 1.0
        assert r.correct <= r.total
        assert r.correct >= 0
