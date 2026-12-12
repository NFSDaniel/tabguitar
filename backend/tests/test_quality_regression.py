"""Slow quality regression: synthetic metrics must meet thresholds and not drop below baseline.

The baseline lives in ``tests/golden/quality_baseline.json`` and is written by
``scripts/evaluate.py --write-baseline``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.support.quality import THRESHOLDS, evaluate_all

BASELINE_PATH = Path(__file__).parent / "golden" / "quality_baseline.json"
MAX_DROP = 0.02


@pytest.fixture(scope="module")
def measured() -> dict[str, float]:
    """Recompute every synthetic metric once for the module."""
    return evaluate_all()


@pytest.fixture(scope="module")
def baseline() -> dict[str, float]:
    """Load the stored baseline."""
    data = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    return {str(key): float(value) for key, value in data.items()}


@pytest.mark.slow
def test_baseline_covers_every_measured_metric(
    measured: dict[str, float], baseline: dict[str, float]
) -> None:
    assert set(baseline) == set(measured)


@pytest.mark.slow
def test_no_metric_drops_more_than_0_02_below_baseline(
    measured: dict[str, float], baseline: dict[str, float]
) -> None:
    drops = {
        key: (baseline[key], value)
        for key, value in measured.items()
        if value < baseline[key] - MAX_DROP
    }

    assert not drops, f"metrics dropped (baseline, measured): {drops}"


@pytest.mark.slow
@pytest.mark.parametrize("key", sorted(THRESHOLDS))
def test_absolute_thresholds_are_met(measured: dict[str, float], key: str) -> None:
    assert measured[key] >= THRESHOLDS[key], f"{key}={measured[key]:.4f} < {THRESHOLDS[key]}"
