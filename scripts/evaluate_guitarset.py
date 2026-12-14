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
The train objective follows the candidate sections: a beat-only space is tuned on ``beat_f``, a
fretboard-only space on ``position_acc``, and a space that touches cleanup or transcription on
``note_f1_clean``.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from tests.support.guitarset import (
    BEAT_SECTION,
    CLEANUP_SECTION,
    FRETBOARD_SECTION,
    SECTION_HEADING,
    SPLIT_SEED,
    SUBSET_SIZE,
    TRANSCRIPTION_SECTION,
    TUNING_HEADING,
    TUNING_OBJECTIVE,
    aggregate,
    annotation_names,
    evaluate_all,
    load_excerpts,
    render_section,
    render_tuning_section,
    replace_doc_section,
    select_subset,
    split_excerpts,
    tune_on_train,
    validate_params,
)

DOC_PATH = ROOT / "docs" / "evaluation.md"

# Parameter sets searched by --tune. The empty set is the shipped default. Step 46 tunes the
# fretboard weights only, so every candidate changes the cost model and nothing else; the
# transcription thresholds (onset 0.5, frame 0.22), the cleanup values and the beat defaults
# stay at the step-45 point they were tuned to. The grid is small on purpose (one candidate per
# modelling question): the weaker/mid/stronger hand-position prior, no string continuity and
# double continuity, a doubled span penalty and a narrower voicing span. The open-string bonus,
# the bass-root weight and ``max_states`` are not candidates: the open bonus is a musical prior
# (the open position must stay attractive but must not own the tab), and GuitarSet excerpts have
# no bass stem, so the objective cannot see the bass-root cost at all.
TUNING_CANDIDATES: tuple[dict[str, Any], ...] = (
    {},
    {"fretboard": {"hand_position_weight": 0.5, "hand_move_weight": 0.5}},
    {"fretboard": {"hand_position_weight": 1.0}},
    {"fretboard": {"hand_position_weight": 4.0, "hand_move_weight": 2.0}},
    {"fretboard": {"string_weight": 0.0}},
    {"fretboard": {"string_weight": 2.0}},
    {"fretboard": {"span_weight": 2.0}},
    {"fretboard": {"max_span": 3}},
)


def tuning_objective(candidates: Sequence[Mapping[str, Any]]) -> str:
    """Return the train objective for a candidate space from the sections it tunes.

    A space that only tunes the ``"beat"`` section is selected on ``"beat_f"`` (higher is
    better), because ``"note_f1_clean"`` is measured after cleanup and cannot react to beat
    knobs. A space that only tunes the ``"fretboard"`` section is selected on
    ``"position_acc"`` (higher is better), because fingering weights only move notes between
    strings. A space that touches ``"cleanup"`` or ``"transcription"`` keeps the note-level
    objective, because those knobs change the cleaned notes themselves.
    """
    sections = {section for params in candidates for section in params}
    if sections <= {BEAT_SECTION}:
        return "beat_f"
    if sections <= {FRETBOARD_SECTION}:
        return "position_acc"
    return TUNING_OBJECTIVE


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
    """Search ``TUNING_CANDIDATES`` on the train half, then report the holdout once.

    One temporary song folder per excerpt holds the decoded audio, and a cache keyed by
    ``(excerpt, onset threshold, frame threshold)`` keeps the raw notes across candidates, so a
    cleanup candidate never re-transcribes.
    """
    train = load_excerpts(args.annotation_dir, names=halves["train"][: args.limit])
    holdout = load_excerpts(args.annotation_dir, names=halves["holdout"][: args.limit])
    objective = tuning_objective(TUNING_CANDIDATES)
    sys.stderr.write(
        f"Tuning on {len(train)} train excerpts (objective {objective}), "
        f"then reporting {len(holdout)} holdout excerpts...\n"
    )
    cache: dict[tuple[str, float, float], Any] = {}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="tabstudio_guitarset_tune_") as tmp:
        work_dir = Path(tmp)
        report = tune_on_train(
            TUNING_CANDIDATES,
            evaluate_train=lambda params: evaluate_all(
                train, args.audio_dir, work_dir, params, cache
            ),
            evaluate_holdout=lambda params: evaluate_all(
                holdout, args.audio_dir, work_dir, params, cache
            ),
            objective=objective,
        )
    wall_seconds = round(time.perf_counter() - started, 1)
    chosen = validate_params(report["params"])
    resolved = {
        BEAT_SECTION: asdict(chosen.beat),
        CLEANUP_SECTION: asdict(chosen.cleanup),
        FRETBOARD_SECTION: asdict(chosen.fretboard),
        TRANSCRIPTION_SECTION: {
            "onset_threshold": chosen.onset_threshold,
            "frame_threshold": chosen.frame_threshold,
        },
    }
    return {
        "split_seed": args.split_seed,
        "candidates": len(TUNING_CANDIDATES),
        "objective": objective,
        "transcriptions": len(cache),
        "wall_seconds": wall_seconds,
        **report,
        "resolved": resolved,
    }


if __name__ == "__main__":
    raise SystemExit(main())
