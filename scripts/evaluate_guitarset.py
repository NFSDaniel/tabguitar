"""Measure TabStudio quality on a GuitarSet subset (real acoustic guitar recordings).

The dataset is not in git. Download it once, in ``eval_data/guitarset/`` (ignored by git)::

    annotation.zip       -> eval_data/guitarset/annotation/*.jams
    audio_mono-mic.zip   -> eval_data/guitarset/audio_mono-mic/*.wav

Then, from ``backend/``::

    python -m uv run python ../scripts/evaluate_guitarset.py [--limit N] [--write-doc]

The microphone recording is placed directly as ``stems/guitar.flac`` (Demucs is bypassed), so
the numbers measure transcription, cleanup, beat tracking and fretboard assignment on real
guitar audio, not source separation. Results are printed as JSON; ``--write-doc`` rewrites the
GuitarSet section of ``docs/evaluation.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from tests.support.guitarset import (
    GuitarSetExcerpt,
    aggregate,
    evaluate_all,
    load_excerpts,
    render_section,
    replace_doc_section,
)

DOC_PATH = ROOT / "docs" / "evaluation.md"


def main() -> int:
    """Run the evaluation; print JSON and optionally rewrite the docs section."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--annotation-dir",
        type=Path,
        default=ROOT / "eval_data" / "guitarset" / "annotation",
    )
    parser.add_argument(
        "--audio-dir",
        type=Path,
        default=ROOT / "eval_data" / "guitarset" / "audio_mono-mic",
    )
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--write-doc", action="store_true")
    parser.add_argument("--json", type=Path, default=None, help="write the raw JSON here")
    parser.add_argument(
        "--from-json",
        type=Path,
        default=None,
        help="reuse saved results instead of running the pipeline",
    )
    args = parser.parse_args()

    if args.from_json is not None:
        results = json.loads(args.from_json.read_text(encoding="utf-8"))["excerpts"]
    else:
        excerpts: list[GuitarSetExcerpt] = load_excerpts(args.annotation_dir, args.limit)
        if not excerpts:
            sys.stderr.write(f"No JAMS files in {args.annotation_dir}\n")
            return 1
        sys.stderr.write(f"Evaluating {len(excerpts)} excerpts...\n")
        results = evaluate_all(excerpts, args.audio_dir)
    payload = {"excerpts": results, "mean": aggregate(results)}
    sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    if args.json is not None:
        args.json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        sys.stderr.write(f"wrote {args.json}\n")
    if args.write_doc:
        document = DOC_PATH.read_text(encoding="utf-8")
        DOC_PATH.write_text(
            replace_doc_section(document, render_section(results)),
            encoding="utf-8",
            newline="\n",
        )
        sys.stderr.write(f"wrote {DOC_PATH}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
