"""Measure TabStudio quality on synthetic fixtures; optionally write the baseline and the doc.

Run from ``backend/``::

    python -m uv run python ../scripts/evaluate.py [--write-baseline] [--write-doc]

The synthetic guitar audio is placed directly as ``stems/guitar.flac`` (Demucs is bypassed), so
the numbers measure the downstream algorithms only. They do not validate separation or
real-guitar transcription quality.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from tests.support.quality import THRESHOLDS, evaluate_all

BASELINE_PATH = BACKEND / "tests" / "golden" / "quality_baseline.json"
DOC_PATH = ROOT / "docs" / "evaluation.md"

_FIXTURE_LABELS = {
    "clean": "Clean notes (single-note melody)",
    "distorted": "Distorted power-chord riff",
    "ramp": "Tempo ramp 100 to 130 BPM",
}
_METRICS = (
    ("note_f1", "Note F1 after cleanup (onset +-50 ms, exact pitch)"),
    ("note_f1_raw", "Note F1 of raw Basic Pitch output (same matching)"),
    ("beat_f", "Beat F-measure (+-70 ms)"),
    ("position_acc", "String/fret accuracy, full pipeline"),
    ("position_acc_perfect_notes", "String/fret accuracy, fretboard given perfect notes"),
)


def _verdict(key: str, value: float) -> str:
    """Return PASS or FAIL against the threshold of ``key``, or a dash when it has none."""
    threshold = THRESHOLDS.get(key)
    if threshold is None:
        return "-"
    return "PASS" if value >= threshold else "FAIL"


def render_doc(results: dict[str, float]) -> str:
    """Render docs/evaluation.md from the measured values."""
    rows: list[str] = []
    for fixture, label in _FIXTURE_LABELS.items():
        for metric, description in _METRICS:
            key = f"{fixture}.{metric}"
            threshold = THRESHOLDS.get(key)
            limit = "-" if threshold is None else f">= {threshold:.2f}"
            rows.append(
                f"| {label} | {description} | {results[key]:.4f} | {limit} | "
                f"{_verdict(key, results[key])} | synthetic |"
            )
    table = "\n".join(rows)
    return f"""# Evaluation

Quality measurements for the TabStudio pipeline. Regenerate the synthetic table and the
baseline with `cd backend && uv run python ../scripts/evaluate.py --write-baseline --write-doc`,
then refresh the GuitarSet section with
`uv run python ../scripts/evaluate_guitarset.py --write-doc` (both in that order; the second
command rewrites only the GuitarSet section).

## Synthetic fixtures (baseline)

| Fixture | Metric | Value | Threshold | Result | Source |
|---|---|---|---|---|---|
{table}

**Synthetic rows do NOT validate source separation or real-guitar transcription quality.**
The synthetic guitar audio (Karplus-Strong plucks, optionally through a tanh waveshaper) is
written directly as `stems/guitar.flac`, bypassing Demucs, because the synthetic stem is
near-mute after separation (ADR-0002). The numbers measure only the downstream algorithms
(Basic Pitch, cleanup, beat tracking, quantization, fretboard) on idealised audio.

Notes on the measurements:

- The string/fret ground truth is the position the generator was told to play. Many pitches
  have several playable positions, so a different but valid fingering counts as an error.
- "Fretboard given perfect notes" feeds the ground-truth notes and beat grid straight into
  `assign_positions`, isolating the fingering heuristics from transcription errors.
- Thresholds (clean note F1 >= 0.9, distorted note F1 >= 0.7, beat F >= 0.9 on every fixture)
  are the initial values from plan.md step 22 and must be confirmed by the user. Rows without a
  threshold are tracked only by the regression test (a drop of more than 0.02 fails).
- The baseline stored in `backend/tests/golden/quality_baseline.json` is written by
  `evaluate.py --write-baseline`; `backend/tests/test_quality_regression.py` (slow) compares
  against it.

## GuitarSet subset (pending: needs dataset download approved by the user)

Not measured. This section needs a GuitarSet subset (CC BY 4.0), whose download the user has
not yet approved. Once it is available, the fretboard algorithm receives the annotated notes
and string/fret accuracy is measured against the annotations. No values are reported here.

## Real songs checklist (pending: needs the user)

Not measured. This section needs 1-2 real songs chosen by the user, who must listen to
`guitar.flac`, compare the ASCII TAB with a known TAB, run both `guitar` and `guitar+other`
sources, rate the Signalsmith playback at 0.5x and 0.75x (ADR-0003), and run
`python -m tabstudio process <song> --print`. No observations are recorded here.
"""


def main() -> int:
    """Run the evaluation and write the requested files; return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-baseline", action="store_true", help="store the baseline JSON")
    parser.add_argument("--write-doc", action="store_true", help="write docs/evaluation.md")
    args = parser.parse_args()

    results = evaluate_all()
    sys.stdout.write(json.dumps(results, indent=2) + "\n")
    if args.write_baseline:
        BASELINE_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write(f"wrote {BASELINE_PATH}\n")
    if args.write_doc:
        DOC_PATH.write_text(render_doc(results), encoding="utf-8", newline="\n")
        sys.stdout.write(f"wrote {DOC_PATH}\n")
    failed = [key for key, limit in THRESHOLDS.items() if results[key] < limit]
    for key in failed:
        sys.stdout.write(f"FAIL {key}: {results[key]:.4f} < {THRESHOLDS[key]:.2f}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
