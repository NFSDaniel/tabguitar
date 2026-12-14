"""GuitarSet evaluation support: annotation parsing, excerpt selection and per-excerpt metrics.

GuitarSet (Xi et al., 2018, CC BY 4.0) provides per-excerpt JAMS annotations and a mono
microphone recording of an acoustic guitar. Each JAMS file has six ``note_midi`` annotations,
one per string (``annotation_metadata.data_source`` 0 = low E ... 5 = high e), which gives
the string/fret ground truth: the string is ``6 - data_source`` and the fret follows from the
rounded MIDI pitch and the standard tuning.

The microphone recording is written directly as ``stems/guitar.flac``, so Demucs is bypassed
and the numbers measure transcription, cleanup, beat tracking, quantization and fretboard
assignment on real guitar audio.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

import mir_eval.beat
import numpy as np
from tabstudio.audio_io import decode_to_canonical
from tabstudio.beats import (
    BeatChoice,
    BeatChoiceParams,
    RawBeats,
    build_beat_grid,
    choose_beats,
    detect_beats,
    plausible_beats,
)
from tabstudio.cleanup import CleanupParams, NoteGroup, clean_notes
from tabstudio.fretboard import FretCost, assign_positions
from tabstudio.quantize import quantize
from tabstudio.song_model import TUNINGS, Tuning
from tabstudio.transcription import (
    FRAME_THRESHOLD,
    ONSET_THRESHOLD,
    RawNote,
    transcribe_raw,
)
from tests.support.quality import note_f1, position_accuracy

STANDARD = Tuning("standard", TUNINGS["standard"])
CHORD_ONSET_WINDOW_SEC = 0.04
ROUND_DIGITS = 4
_GUITARSET_STRINGS = 6
SECTION_HEADING = "## GuitarSet subset"
TUNING_HEADING = "## Tuning protocol"
BEAT_SECTION = "beat"
CLEANUP_SECTION = "cleanup"
FRETBOARD_SECTION = "fretboard"
TRANSCRIPTION_SECTION = "transcription"
TRANSCRIPTION_KNOBS = ("onset_threshold", "frame_threshold")
_TUPLE_CLEANUP_KNOBS = (
    "harmonic_intervals",
    "power_chord_intervals",
    "power_stack_intervals",
    "ghost_intervals",
)
SUBSET_SIZE = 30
SPLIT_SEED = 20261214
TUNING_OBJECTIVE = "note_f1_clean"
METRICS = (
    ("note_f1_raw", "Note F1 of raw Basic Pitch output"),
    ("note_f1_clean", "Note F1 after cleanup"),
    ("beat_f", "Beat F-measure (+-70 ms), chosen grid (product path)"),
    ("beat_f_tracker", "Beat F-measure (+-70 ms), tracker grid before the choice"),
    ("tempo_error_pct", "Tempo error (%), chosen grid (product path)"),
    ("tempo_error_pct_tracker", "Tempo error (%), tracker grid before the choice"),
    ("position_acc", "String/fret accuracy, full pipeline"),
    ("position_acc_perfect_notes", "String/fret accuracy, fretboard given perfect notes"),
)
_NEXT_SECTION = re.compile(r"^## ", re.MULTILINE)


@dataclass(frozen=True)
class GuitarSetNote:
    """One annotated note: onset, duration, pitch and the annotated string/fret position."""

    t: float
    duration: float
    midi: int
    string: int
    fret: int


@dataclass(frozen=True)
class GuitarSetExcerpt:
    """Annotations of one GuitarSet excerpt, ready for evaluation."""

    name: str
    notes: tuple[GuitarSetNote, ...]
    beats: tuple[float, ...]
    downbeats: tuple[float, ...]
    tempo_bpm: float
    duration_sec: float
    skipped_notes: int


def parse_annotation(path: Path) -> GuitarSetExcerpt:
    """Read a GuitarSet JAMS file into an excerpt with string/fret ground truth.

    Notes whose pitch does not map to a fret in ``0..24`` on the standard tuning are
    skipped and counted in ``skipped_notes``. Beats are sorted and de-duplicated;
    downbeats are the beats with ``value.position == 1``.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    notes: list[GuitarSetNote] = []
    beats: list[float] = []
    downbeats: list[float] = []
    tempo_bpm = 0.0
    skipped = 0
    for annotation in data["annotations"]:
        namespace = annotation["namespace"]
        if namespace == "note_midi":
            source = int(annotation["annotation_metadata"]["data_source"])
            string = _GUITARSET_STRINGS - source
            open_midi = STANDARD.midi[string - 1]
            for entry in annotation["data"]:
                midi = round(float(entry["value"]))
                fret = midi - open_midi
                if not 0 <= fret <= 24:
                    skipped += 1
                    continue
                notes.append(
                    GuitarSetNote(
                        t=float(entry["time"]),
                        duration=float(entry.get("duration") or 0.0),
                        midi=midi,
                        string=string,
                        fret=fret,
                    )
                )
        elif namespace == "beat_position":
            for entry in annotation["data"]:
                position = int(entry["value"]["position"])
                beats.append(float(entry["time"]))
                if position == 1:
                    downbeats.append(float(entry["time"]))
        elif namespace == "tempo" and tempo_bpm == 0.0:
            tempo_bpm = float(annotation["data"][0]["value"])

    return GuitarSetExcerpt(
        name=Path(path).stem,
        notes=tuple(sorted(notes, key=lambda note: (note.t, note.midi))),
        beats=tuple(sorted(set(beats))),
        downbeats=tuple(sorted(set(downbeats))),
        tempo_bpm=tempo_bpm,
        duration_sec=float(data["file_metadata"]["duration"]),
        skipped_notes=skipped,
    )


def excerpt_parts(name: str) -> tuple[str, str, str]:
    """Split an excerpt name (``00_Rock1-90-C#_comp``) into player, style and kind."""
    player, key, kind = name.split("_")
    return player, key.split("-", 1)[0], kind


def select_subset(names: list[str], limit: int = 30) -> list[str]:
    """Pick a deterministic subset covering every style once per kind, players spread evenly.

    For each kind (``comp``, ``solo``) the 15 styles are ordered alphabetically and the j-th
    style goes to player ``(j + kind_offset) % 6``; the offset advances by 3 per kind, so each
    player ends up with five excerpts and both kinds cover all six players. ``limit`` caps the
    result from the front.
    """
    kinds = sorted({excerpt_parts(name)[2] for name in names})
    chosen: list[str] = []
    for kind_index, kind in enumerate(kinds):
        styles = sorted(
            {excerpt_parts(name)[1] for name in names if excerpt_parts(name)[2] == kind}
        )
        offset = (kind_index * 3) % 6
        for index, style in enumerate(styles):
            player = f"{(index + offset) % 6:02d}"
            candidates = sorted(
                name for name in names if excerpt_parts(name) == (player, style, kind)
            )
            if candidates:
                chosen.append(candidates[0])
    return chosen[:limit]


def split_excerpts(names: Sequence[str], seed: int = SPLIT_SEED) -> dict[str, list[str]]:
    """Split excerpt names into a 50/50 ``train`` and ``holdout`` half, balanced by kind and player.

    Names are grouped into ``(kind, player)`` cells. Inside a cell the order is a SHA-256 hash of
    the seed and the name, so the result depends only on the names and the seed, never on the
    input order or the filesystem. Each cell gives ``floor(n / 2)`` names to each half; the odd
    leftovers go to whichever half is smaller so far (``train`` on ties).
    """
    cells: dict[tuple[str, str], list[str]] = {}
    for name in sorted(names):
        player, _, kind = excerpt_parts(name)
        cells.setdefault((kind, player), []).append(name)
    halves: dict[str, list[str]] = {"train": [], "holdout": []}
    leftovers: list[str] = []
    for key in sorted(cells):
        ordered = sorted(cells[key], key=lambda name: _seeded_rank(name, seed))
        pairs = len(ordered) // 2
        halves["train"] += ordered[:pairs]
        halves["holdout"] += ordered[pairs : 2 * pairs]
        leftovers += ordered[2 * pairs :]
    for name in leftovers:
        target = "holdout" if len(halves["train"]) > len(halves["holdout"]) else "train"
        halves[target].append(name)
    return {half: sorted(items) for half, items in halves.items()}


def _seeded_rank(name: str, seed: int) -> str:
    """Return a stable pseudo-random sort key for ``name`` under ``seed``."""
    return hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()


@dataclass(frozen=True)
class ResolvedParams:
    """Validated knobs of the four tunable sections: beat, cleanup, fretboard, transcription."""

    beat: BeatChoiceParams
    cleanup: CleanupParams
    fretboard: FretCost
    onset_threshold: float
    frame_threshold: float

    def transcription_key(self) -> tuple[float, float]:
        """Return the ``(onset, frame)`` pair that decides whether a re-transcription is needed."""
        return self.onset_threshold, self.frame_threshold


def validate_params(params: Mapping[str, Any]) -> ResolvedParams:
    """Resolve a section -> knobs mapping into typed parameters, rejecting unknown names.

    The four wired sections are ``"beat"`` (fields of ``BeatChoiceParams``), ``"cleanup"``
    (fields of ``CleanupParams``), ``"fretboard"`` (fields of ``FretCost``) and
    ``"transcription"`` (``"onset_threshold"`` and ``"frame_threshold"``). An empty mapping
    means every section keeps its defaults, and a section may be omitted. Sequence knobs are
    converted to tuples so that runs stay hashable and stable, and ``tempo_candidates`` (a
    beat knob) is converted to a tuple of floats.

    Raises:
        ValueError: If a section or a knob name is unknown.
    """
    sections = {BEAT_SECTION, CLEANUP_SECTION, FRETBOARD_SECTION, TRANSCRIPTION_SECTION}
    unknown_sections = sorted(set(params) - sections)
    if unknown_sections:
        raise ValueError(
            f"unknown parameter section(s): {unknown_sections!r}; "
            f"known sections are {sorted(sections)!r}"
        )
    beat_kwargs = dict(params.get(BEAT_SECTION, {}))
    beat_known = {field.name for field in fields(BeatChoiceParams)}
    _reject_unknown(BEAT_SECTION, beat_kwargs, beat_known)
    if "tempo_candidates" in beat_kwargs:
        beat_kwargs["tempo_candidates"] = tuple(
            float(value) for value in beat_kwargs["tempo_candidates"]
        )
    cleanup_kwargs = dict(params.get(CLEANUP_SECTION, {}))
    cleanup_known = {field.name for field in fields(CleanupParams)}
    _reject_unknown(CLEANUP_SECTION, cleanup_kwargs, cleanup_known)
    for knob in _TUPLE_CLEANUP_KNOBS:
        if knob in cleanup_kwargs:
            cleanup_kwargs[knob] = tuple(int(value) for value in cleanup_kwargs[knob])
    fretboard_kwargs = dict(params.get(FRETBOARD_SECTION, {}))
    _reject_unknown(FRETBOARD_SECTION, fretboard_kwargs, {field.name for field in fields(FretCost)})
    transcription_kwargs = dict(params.get(TRANSCRIPTION_SECTION, {}))
    _reject_unknown(TRANSCRIPTION_SECTION, transcription_kwargs, set(TRANSCRIPTION_KNOBS))
    return ResolvedParams(
        beat=BeatChoiceParams(**beat_kwargs),
        cleanup=CleanupParams(**cleanup_kwargs),
        fretboard=FretCost(**fretboard_kwargs),
        onset_threshold=float(transcription_kwargs.get("onset_threshold", ONSET_THRESHOLD)),
        frame_threshold=float(transcription_kwargs.get("frame_threshold", FRAME_THRESHOLD)),
    )


def _reject_unknown(section: str, knobs: Mapping[str, Any], known: set[str]) -> None:
    """Raise ``ValueError`` naming the ``section`` knobs that are not in ``known``."""
    unknown = sorted(set(knobs) - known)
    if unknown:
        raise ValueError(f"unknown {section} parameter(s): {unknown!r}; known: {sorted(known)!r}")


def tune_on_train(
    candidates: Sequence[Mapping[str, Any]],
    evaluate_train: Callable[[Mapping[str, Any]], dict[str, dict[str, Any]]],
    evaluate_holdout: Callable[[Mapping[str, Any]], dict[str, dict[str, Any]]],
    objective: str = TUNING_OBJECTIVE,
) -> dict[str, Any]:
    """Pick the candidate with the best train mean, then report the holdout once with it.

    ``evaluate_train`` is called for every candidate in order and returns per-excerpt metrics on
    the train half; the candidate whose train mean of ``objective`` is highest wins (the first
    one on ties). ``evaluate_holdout`` is called exactly once, after the search, with the winner.
    Returns ``{"params", "train", "holdout"}`` where each half holds ``mean`` and ``excerpts``.
    """
    if not candidates:
        raise ValueError("tune_on_train needs at least one candidate")
    best_params: Mapping[str, Any] = candidates[0]
    best_results: dict[str, dict[str, Any]] = {}
    best_score = float("-inf")
    for params in candidates:
        results = evaluate_train(params)
        score = aggregate(results)[objective]
        if score > best_score:
            best_params, best_results, best_score = params, results, score
    holdout_results = evaluate_holdout(best_params)
    return {
        "params": dict(best_params),
        "train": _half_report(best_results),
        "holdout": _half_report(holdout_results),
    }


def _half_report(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Pair per-excerpt metrics with their mean."""
    return {"mean": aggregate(results), "excerpts": results}


def _truth_note_dicts(notes: tuple[GuitarSetNote, ...]) -> list[dict[str, Any]]:
    """Convert annotations to the dict shape ``quality.note_f1`` expects."""
    return [
        {"t_onset": note.t, "t_offset": note.t + note.duration, "midi": note.midi} for note in notes
    ]


def truth_groups(notes: tuple[GuitarSetNote, ...]) -> list[NoteGroup]:
    """Group annotated notes whose onsets fall within a strum window, one group per chord."""
    groups: list[list[GuitarSetNote]] = []
    for note in notes:
        if groups and note.t - groups[-1][0].t <= CHORD_ONSET_WINDOW_SEC:
            groups[-1].append(note)
        else:
            groups.append([note])
    return [
        NoteGroup(
            t=group[0].t,
            notes=tuple(RawNote(note.t, note.t + note.duration, note.midi, 0.8) for note in group),
            chord_name=None,
        )
        for group in groups
    ]


def tempo_error_pct(truth_bpm: float, detected_beats: tuple[float, ...]) -> float:
    """Return the absolute tempo error in percent, from the median detected beat interval.

    Returns 100.0 when fewer than two beats were detected (an unusable tempo estimate).
    """
    intervals = np.diff(np.asarray(detected_beats, dtype=np.float64))
    intervals = intervals[intervals > 0]
    if intervals.size == 0 or truth_bpm <= 0:
        return 100.0
    detected_bpm = 60.0 / float(np.median(intervals))
    return abs(detected_bpm - truth_bpm) / truth_bpm * 100.0


def _choice_label(choice: BeatChoice) -> str:
    """Return the short per-excerpt diagnostic label of a beat choice."""
    if choice.source == "tracker":
        return "tracker"
    if choice.source == "constant":
        return "constant"
    if choice.source == "scaled":
        return f"x{choice.factor:g}"
    return "onset" if choice.factor == 1.0 else f"onset x{choice.factor:g}"


@dataclass(frozen=True)
class ExcerptSource:
    """One decoded excerpt with the outputs that do not depend on the tuned section.

    The raw notes and the tracker beats only change with the transcription thresholds, so a
    tuning search over cleanup or beat knobs prepares each excerpt once and reuses it for every
    candidate. ``onset_threshold``/``frame_threshold`` name the transcription that produced it.
    """

    excerpt: GuitarSetExcerpt
    song_dir: Path
    raw: tuple[RawNote, ...]
    raw_beats: RawBeats
    onset_threshold: float
    frame_threshold: float


def prepare_excerpt(
    excerpt: GuitarSetExcerpt,
    audio_path: Path,
    work_dir: Path,
    *,
    onset_threshold: float = ONSET_THRESHOLD,
    frame_threshold: float = FRAME_THRESHOLD,
) -> ExcerptSource:
    """Decode one excerpt and run the expensive stages that tuning keeps fixed.

    The microphone recording becomes ``audio/mix.flac`` and ``stems/guitar.flac`` of a song
    folder named after the excerpt, so Demucs is bypassed. Basic Pitch and the beat tracker
    run here; ``evaluate_prepared`` then applies a candidate to the cached raw notes.
    """
    song = work_dir / excerpt.name
    decode_to_canonical(Path(audio_path), song / "audio" / "mix.flac")
    (song / "stems").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(song / "audio" / "mix.flac", song / "stems" / "guitar.flac")
    raw = transcribe_raw(
        song,
        guitar_source="guitar",
        onset_threshold=onset_threshold,
        frame_threshold=frame_threshold,
    )
    return ExcerptSource(
        excerpt=excerpt,
        song_dir=song,
        raw=tuple(raw),
        raw_beats=detect_beats(song),
        onset_threshold=onset_threshold,
        frame_threshold=frame_threshold,
    )


def evaluate_prepared(
    source: ExcerptSource, params: ResolvedParams | Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Score one prepared excerpt with a candidate without transcribing it again.

    ``params`` maps a section name to knob values (validated by ``validate_params``) or is an
    already resolved set. Cleanup runs with the ``"cleanup"`` knobs, the beat grid comes from
    ``choose_beats`` with the ``"beat"`` knobs scored against the cleaned note onsets and the
    chord changes of the cleaned groups, so ``beat_f`` and ``tempo_error_pct`` measure the
    product path, and both fretboard assignments use the ``"fretboard"`` knobs.

    Keys: ``note_f1_raw`` (Basic Pitch output), ``note_f1_clean`` (after cleanup),
    ``beat_f`` and ``tempo_error_pct`` (chosen grid, product path), ``beat_f_tracker`` and
    ``tempo_error_pct_tracker`` (the old ``plausible_beats`` grid before the choice, as a
    diagnostic), ``position_acc`` (full pipeline), ``position_acc_perfect_notes`` (fretboard fed
    the annotations) and note counts. ``beat_choice`` is a string diagnostic, not a metric: it
    names the winning candidate (``"tracker"``, ``"x0.5"``, ``"x2"`` or ``"constant"``).
    """
    resolved = (
        params
        if isinstance(params, ResolvedParams)
        else validate_params({} if params is None else params)
    )
    # The chord-change rule lives in the pipeline, so evaluation measures the product path.
    from tabstudio.pipeline import _chord_change_times

    excerpt = source.excerpt
    tuning = STANDARD
    raw = list(source.raw)
    groups = clean_notes(raw, tuning, resolved.cleanup)
    cleaned = [note for group in groups for note in group.notes]
    onsets = [group.t for group in groups]
    tracker_beats = plausible_beats(source.raw_beats, excerpt.duration_sec, onsets)
    choice = choose_beats(
        source.raw_beats,
        excerpt.duration_sec,
        onsets,
        _chord_change_times(groups),
        resolved.beat,
    )
    grid = build_beat_grid(choice.raw, duration=excerpt.duration_sec)
    predicted = assign_positions(quantize(groups, grid), tuning, resolved.fretboard)

    perfect_grid = build_beat_grid(
        RawBeats(excerpt.beats, excerpt.downbeats), duration=excerpt.duration_sec
    )
    perfect = assign_positions(
        quantize(truth_groups(excerpt.notes), perfect_grid), tuning, resolved.fretboard
    )

    truth_notes = _truth_note_dicts(excerpt.notes)
    truth_positions = [(note.string, note.fret) for note in excerpt.notes]
    truth_beats = np.asarray(excerpt.beats, dtype=np.float64)
    detected = np.asarray(choice.raw.beats, dtype=np.float64)
    tracker_detected = np.asarray(tracker_beats.beats, dtype=np.float64)

    metrics: dict[str, Any] = {
        "note_f1_raw": note_f1(truth_notes, raw),
        "note_f1_clean": note_f1(truth_notes, cleaned),
        "beat_f": float(mir_eval.beat.f_measure(truth_beats, detected)),
        "beat_f_tracker": float(mir_eval.beat.f_measure(truth_beats, tracker_detected)),
        "tempo_error_pct": tempo_error_pct(excerpt.tempo_bpm, choice.raw.beats),
        "tempo_error_pct_tracker": tempo_error_pct(excerpt.tempo_bpm, tracker_beats.beats),
        "position_acc": position_accuracy(truth_notes, truth_positions, predicted),
        "position_acc_perfect_notes": position_accuracy(truth_notes, truth_positions, perfect),
        "truth_notes": float(len(excerpt.notes)),
        "estimated_notes": float(len(cleaned)),
        "beat_choice": _choice_label(choice),
    }
    return {
        key: round(value, ROUND_DIGITS) if isinstance(value, float) else value
        for key, value in metrics.items()
    }


def evaluate_excerpt(
    excerpt: GuitarSetExcerpt,
    audio_path: Path,
    work_dir: Path,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare one excerpt and score it with ``params`` (see ``evaluate_prepared``)."""
    resolved = validate_params({} if params is None else params)
    source = prepare_excerpt(
        excerpt,
        audio_path,
        work_dir,
        onset_threshold=resolved.onset_threshold,
        frame_threshold=resolved.frame_threshold,
    )
    return evaluate_prepared(source, resolved)


def evaluate_all(
    excerpts: list[GuitarSetExcerpt],
    audio_dir: Path,
    work_dir: Path | None = None,
    params: Mapping[str, Any] | None = None,
    cache: dict[tuple[str, float, float], ExcerptSource] | None = None,
) -> dict[str, dict[str, Any]]:
    """Evaluate excerpts and return per-excerpt metrics keyed by excerpt name.

    Audio files in ``audio_dir`` are named ``<excerpt>_mic.wav`` (mono microphone mixes
    shipped in ``audio_mono-mic.zip``). ``params`` is forwarded to every excerpt.

    ``cache`` lets a tuning run prepare each excerpt once per transcription threshold pair:
    the key is ``(excerpt name, onset threshold, frame threshold)``, so candidates that only
    change cleanup or beat knobs reuse the raw notes and the tracker beats. A cache needs a
    ``work_dir`` that outlives the calls, because the prepared sources point into it.
    """
    resolved = validate_params({} if params is None else params)
    if cache is not None and work_dir is None:
        raise ValueError("a transcription cache needs a work_dir that outlives the calls")
    results: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="tabstudio_guitarset_") as tmp:
        root = Path(tmp) if work_dir is None else work_dir
        for excerpt in excerpts:
            key = (excerpt.name, *resolved.transcription_key())
            source = cache.get(key) if cache is not None else None
            if source is None:
                source = prepare_excerpt(
                    excerpt,
                    audio_dir / f"{excerpt.name}_mic.wav",
                    root,
                    onset_threshold=resolved.onset_threshold,
                    frame_threshold=resolved.frame_threshold,
                )
                if cache is not None:
                    cache[key] = source
            results[excerpt.name] = evaluate_prepared(source, resolved)
    return results


def aggregate(results: dict[str, dict[str, Any]]) -> dict[str, float]:
    """Return the mean of every numeric metric across the evaluated excerpts.

    String diagnostics such as ``beat_choice`` are skipped, so they never leak into a mean.
    """
    if not results:
        return {}
    first = next(iter(results.values()))
    keys = sorted(key for key, value in first.items() if isinstance(value, (int, float)))
    return {
        key: round(float(np.mean([metrics[key] for metrics in results.values()])), ROUND_DIGITS)
        for key in keys
    }


def annotation_names(annotation_dir: Path) -> list[str]:
    """Return the sorted excerpt names (JAMS file stems) found in ``annotation_dir``."""
    return sorted(path.stem for path in Path(annotation_dir).glob("*.jams"))


def load_excerpts(
    annotation_dir: Path, limit: int = 30, *, names: list[str] | None = None
) -> list[GuitarSetExcerpt]:
    """Parse the selected subset of JAMS files from ``annotation_dir``.

    With ``names`` given, exactly those excerpts are parsed and ``limit`` is ignored.
    """
    chosen = select_subset(annotation_names(annotation_dir), limit) if names is None else names
    return [parse_annotation(Path(annotation_dir) / f"{name}.jams") for name in chosen]


def render_section(results: dict[str, dict[str, Any]]) -> str:
    """Render the GuitarSet section of ``docs/evaluation.md`` from per-excerpt metrics."""
    rows: list[str] = []
    for name, metrics in results.items():
        _, style, kind = excerpt_parts(name)
        values = " | ".join(f"{metrics[key]:.4f}" for key, _ in METRICS)
        rows.append(f"| {name} | {style} / {kind} | {values} |")
    means = aggregate(results)
    means_by_kind = {
        kind: aggregate(
            {name: metrics for name, metrics in results.items() if excerpt_parts(name)[2] == kind}
        )
        for kind in sorted({excerpt_parts(name)[2] for name in results})
    }
    mean_values = " | ".join(f"{means[key]:.4f}" for key, _ in METRICS)
    kind_rows = [
        f"| **Mean ({kind})** | | "
        + " | ".join(f"{kind_means[key]:.4f}" for key, _ in METRICS)
        + " |"
        for kind, kind_means in means_by_kind.items()
    ]
    headers = " | ".join(description for _, description in METRICS)
    widths = " | ".join("---" for _ in METRICS)
    return f"""{SECTION_HEADING} (real acoustic guitar, {len(results)} excerpts)

Source: GuitarSet (Xi et al., 2018, CC BY 4.0), hand-annotated microphone recordings. The
subset is deterministic: for each kind (comp/solo) the 15 styles are ordered alphabetically and
the j-th style is taken from player ``(j + kind_offset) % 6`` (offset 0 for comp, 3 for solo),
so every style appears once per kind, both kinds cover all six players and each player appears
five times. The microphone recording is used directly as the guitar stem, so these rows
measure the downstream algorithms on real guitar audio but **not** source separation.

| Excerpt | Style / kind | {headers} |
| --- | --- | {widths} |
{chr(10).join(rows)}
{chr(10).join(kind_rows)}
| **Mean** | | {mean_values} |

Notes:

- String/fret ground truth comes from the per-string JAMS annotations (`data_source` 0 =
  low E ... 5 = high e); the fret follows from the rounded MIDI pitch in standard tuning.
- "Fretboard given perfect notes" feeds the annotated notes and annotated beat grid straight
  into `assign_positions`, isolating the fingering algorithm from transcription errors.
- Full-pipeline string/fret accuracy also counts missed or wrong pitches as errors.
- String/fret accuracy uses the shipped `FretCost` weights (step 46: string continuity, hand
  position and a bass-root cost). These excerpts bypass Demucs, so there is no bass stem and the
  bass-root anchoring is inactive here; it only affects the product path of a real mix.
- "chosen grid" columns measure the product path: the tracked grid, its half or double tempo or
  a constant-tempo fallback, chosen by `choose_beats` against the cleaned note onsets and the
  chord changes. Candidates whose median beat interval implies a tempo above 190 bpm are
  skipped, so a dense onset pattern cannot pass for a doubled beat.
- The constant-tempo fallback starts its grid at 0 s (the start of the audio) and fits the tempo
  at the beat level, falling back to the eighth-note grid only when no beat-level fit is strong;
  this keeps a steady pulse from being halved.
- "tracker grid before the choice" columns keep the older `plausible_beats` grid (the tracker, or
  a constant-tempo grid when it looks implausible) so the effect of the choice can be read off
  the same row. Tempo error is measured against the annotated tempo (median beat interval).
- "comp" excerpts are steady chord accompaniment and "solo" excerpts are improvised melody.
  The beat tracker is reliable on comp (steady strumming) and commonly locks onto half or double
  tempo on solo (no percussion); the scoring above tries to correct that only when the note
  onsets clearly favour another grid. See the per-kind means.
- The dataset is not in git: download `annotation.zip` and `audio_mono-mic.zip` from Zenodo
  record 3371780 into `eval_data/guitarset/` (`annotation/` and `audio_mono-mic/` folders).

"""


def _changed_knobs(resolved: Mapping[str, Any]) -> dict[str, Any]:
    """Return only the resolved knobs that differ from their typed defaults."""
    defaults: dict[str, dict[str, Any]] = {
        BEAT_SECTION: asdict(BeatChoiceParams()),
        CLEANUP_SECTION: asdict(CleanupParams()),
        FRETBOARD_SECTION: asdict(FretCost()),
        TRANSCRIPTION_SECTION: {
            "onset_threshold": ONSET_THRESHOLD,
            "frame_threshold": FRAME_THRESHOLD,
        },
    }
    changed: dict[str, Any] = {}
    for section, values in resolved.items():
        if not isinstance(values, Mapping):
            changed[section] = values
            continue
        known = defaults.get(section, {})
        difference = {
            key: value for key, value in values.items() if not _same_knob(known.get(key), value)
        }
        if difference or section not in defaults:
            changed[section] = difference
    return changed


def _same_knob(default: Any, value: Any) -> bool:
    """Compare two knob values, treating lists and tuples with the same items as equal."""
    if isinstance(default, (list, tuple)) and isinstance(value, (list, tuple)):
        return list(default) == list(value)
    return default == value


def render_tuning_section(report: dict[str, Any]) -> str:
    """Render the "Tuning protocol" section from a ``tune_on_train`` report plus its split seed."""
    rows: list[str] = []
    for half in ("train", "holdout"):
        means = report[half]["mean"]
        values = " | ".join(f"{means[key]:.4f}" for key, _ in METRICS)
        rows.append(f"| {half} | {len(report[half]['excerpts'])} | {values} |")
    headers = " | ".join(description for _, description in METRICS)
    widths = " | ".join("---" for _ in METRICS)
    params = json.dumps(_changed_knobs(report.get("resolved", report["params"])), sort_keys=True)
    objective = report.get("objective", TUNING_OBJECTIVE)
    return f"""{TUNING_HEADING}

The 30 excerpts of the GuitarSet subset are split 50/50 into `train` (15) and `holdout` (15)
by `split_excerpts` (seed {report["split_seed"]}). The split is balanced: each (kind, player) cell
differs by at most one excerpt between the halves, and both halves contain comp and solo. It
depends only on the excerpt ids and the seed.

Protocol:

- `--tune` evaluates every candidate of `TUNING_CANDIDATES` on `train` only and keeps the one
  with the highest train mean of `{objective}`. Only train metrics are used to choose.
- The objective follows the candidate sections: a space that only tunes the `beat` section is
  selected on `beat_f` (higher is better), because `note_f1_clean` is measured after cleanup and
  cannot be changed by beat knobs. A space that only tunes the `fretboard` section is selected on
  `position_acc` (higher is better), because the weights only move notes between strings. A space
  that touches `cleanup` or `transcription` uses `{TUNING_OBJECTIVE}` (higher is better).
- The holdout is evaluated exactly once, after the search, with the chosen candidate. It is
  never evaluated inside the search loop and no parameter is chosen from it.
- Re-running `--tune` after reading holdout numbers and changing the candidates counts as tuning
  on the holdout; the holdout is then spent and a fresh split seed is needed.
- The candidate space has {report["candidates"]} candidate(s); the chosen parameters are `{params}`
  (only knobs that differ from the typed defaults are listed; `{{}}` means the shipped defaults).
- Each excerpt is transcribed once per `(onset_threshold, frame_threshold)` pair and the raw
  notes are reused by every candidate that keeps the thresholds, so cleanup and fretboard knobs
  cost only the cheap downstream stages. The search ran {report.get("transcriptions", "?")}
  transcriptions (train plus the single holdout pass) and took {report.get("wall_seconds", "?")} s
  of wall time.
- The wired knobs are the `beat` section (`BeatChoiceParams` fields), the `cleanup` section
  (`CleanupParams` fields), the `fretboard` section (`FretCost` fields) and
  `onset_threshold` / `frame_threshold` in `transcription`. The `{{}}` candidate means the
  shipped defaults. The shipped defaults are the ones `--tune` selects on train, and the resolved
  values are printed above.
- `--split train|holdout` measures one half on its own for diagnosis; `--split-seed` overrides
  the seed (changing it creates a new split, so it counts as a new holdout).

| Half | Excerpts | {headers} |
| --- | --- | {widths} |
{chr(10).join(rows)}

"""


def replace_doc_section(document: str, section: str, heading: str = SECTION_HEADING) -> str:
    """Replace the section starting at ``heading`` with ``section``, keeping later sections.

    If the document has no such heading, ``section`` is appended at the end.
    """
    if heading not in document:
        return document.rstrip("\n") + "\n\n" + section
    start = document.index(heading)
    match = _NEXT_SECTION.search(document, start + len(heading))
    end = match.start() if match else len(document)
    return document[:start] + section + document[end:]
