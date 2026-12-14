"""Measure TabStudio quality on a GuitarSet subset (real acoustic guitar recordings).

The dataset is not in git. Download it once, in ``eval_data/guitarset/`` (ignored by git)::

    annotation.zip       -> eval_data/guitarset/annotation/*.jams
    audio_mono-mic.zip   -> eval_data/guitarset/audio_mono-mic/*.wav

Then, from ``backend/``::

    python -m uv run python ../scripts/evaluate_guitarset.py [--limit N] [--write-doc]
    python -m uv run python ../scripts/evaluate_guitarset.py --tune --write-doc
    python -m uv run python ../scripts/evaluate_guitarset.py --split train|holdout

The microphone recording is placed directly as ``stems/guitar.flac`` (Demucs is bypassed), so
the numbers measure transcription, cleanup, beat tracking and fretboard assignment on real
guitar audio, not source separation. Results are printed as JSON; ``--write-doc`` rewrites the
GuitarSet section of ``docs/evaluation.md`` (or, with ``--tune``, the "Tuning protocol" section).

Without ``--tune`` all excerpts (or one half with ``--split``) are measured. With ``--tune``,
candidates are searched on the train half only and the holdout half is reported once at the end.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from tests.support.guitarset import (
    SECTION_HEADING,
    SPLIT_SEED,
    SUBSET_SIZE,
    TUNING_HEADING,
    aggregate,
    annotation_names,
    evaluate_all,
    load_excerpts,
    render_section,
    render_tuning_section,
    replace_doc_section,
    require_wired_params,
    select_subset,
    split_excerpts,
    tune_on_train,
)

DOC_PATH = ROOT / "docs" / "evaluation.md"

# Parameter sets searched by --tune. Only the empty set (the current defaults) exists yet:
# the pipeline stages do not take parameters, so the search currently runs the defaults once.
TUNING_CANDIDATES: tuple[dict[str, Any], ...] = ({},)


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
    parser.add_argument(
        "--tune",
        action="store_true",
        help="search candidates on train only, then report train and holdout once",
    )
    parser.add_argument(
        "--split",
        choices=("train", "holdout", "all"),
        default="all",
        help="measure one half of the 50/50 split (not with --tune)",
    )
    parser.add_argument(
        "--split-seed", type=int, default=SPLIT_SEED, help="seed of the 50/50 split"
    )
    args = parser.parse_args()
    if args.tune and args.split != "all":
        parser.error("--tune reports both halves; do not combine it with --split")
    if args.tune and args.from_json is not None:
        parser.error("--tune cannot reuse saved results (--from-json)")
    if args.write_doc and args.split != "all":
        parser.error("--write-doc rewrites the section for all excerpts; use --split all")

    if args.from_json is not None:
        results = json.loads(args.from_json.read_text(encoding="utf-8"))["excerpts"]
        payload: dict[str, Any] = {"excerpts": results, "mean": aggregate(results)}
    else:
        pool = select_subset(annotation_names(args.annotation_dir), SUBSET_SIZE)
        if not pool:
            sys.stderr.write(f"No JAMS files in {args.annotation_dir}\n")
            return 1
        halves = split_excerpts(pool, args.split_seed)
        if args.tune:
            payload = _tune(args, halves)
        else:
            names = pool if args.split == "all" else halves[args.split]
            excerpts = load_excerpts(args.annotation_dir, names=names[: args.limit])
            if not excerpts:
                sys.stderr.write(f"No excerpts selected in {args.annotation_dir}\n")
                return 1
            sys.stderr.write(f"Evaluating {len(excerpts)} excerpts...\n")
            results = evaluate_all(excerpts, args.audio_dir)
            payload = {"excerpts": results, "mean": aggregate(results)}

    sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    if args.json is not None:
        args.json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        sys.stderr.write(f"wrote {args.json}\n")
    if args.write_doc:
        if args.tune:
            section, heading = render_tuning_section(payload), TUNING_HEADING
        else:
            section, heading = render_section(payload["excerpts"]), SECTION_HEADING
        document = DOC_PATH.read_text(encoding="utf-8")
        DOC_PATH.write_text(
            replace_doc_section(document, section, heading=heading),
            encoding="utf-8",
            newline="\n",
        )
        sys.stderr.write(f"wrote {DOC_PATH}\n")
    return 0


def _tune(args: argparse.Namespace, halves: dict[str, list[str]]) -> dict[str, Any]:
    """Search ``TUNING_CANDIDATES`` on the train half, then report the holdout once."""
    train = load_excerpts(args.annotation_dir, names=halves["train"][: args.limit])
    holdout = load_excerpts(args.annotation_dir, names=halves["holdout"][: args.limit])
    sys.stderr.write(
        f"Tuning on {len(train)} train excerpts, then reporting {len(holdout)} holdout excerpts...\n"
    )
    report = tune_on_train(
        TUNING_CANDIDATES,
        evaluate_train=lambda params: (
            require_wired_params(params) or evaluate_all(train, args.audio_dir)
        ),
        evaluate_holdout=lambda params: (
            require_wired_params(params) or evaluate_all(holdout, args.audio_dir)
        ),
    )
    return {"split_seed": args.split_seed, "candidates": len(TUNING_CANDIDATES), **report}


if __name__ == "__main__":
    raise SystemExit(main())
