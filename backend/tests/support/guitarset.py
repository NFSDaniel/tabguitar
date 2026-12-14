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

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mir_eval.beat
import numpy as np
from tabstudio.audio_io import decode_to_canonical
from tabstudio.beats import RawBeats, build_beat_grid, detect_beats
from tabstudio.cleanup import NoteGroup, clean_notes
from tabstudio.fretboard import assign_positions
from tabstudio.quantize import quantize
from tabstudio.song_model import TUNINGS, Tuning
from tabstudio.transcription import RawNote, transcribe_raw
from tests.support.quality import note_f1, position_accuracy

STANDARD = Tuning("standard", TUNINGS["standard"])
CHORD_ONSET_WINDOW_SEC = 0.04
ROUND_DIGITS = 4
_GUITARSET_STRINGS = 6
SECTION_HEADING = "## GuitarSet subset"
METRICS = (
    ("note_f1_raw", "Note F1 of raw Basic Pitch output"),
    ("note_f1_clean", "Note F1 after cleanup"),
    ("beat_f", "Beat F-measure (+-70 ms)"),
    ("tempo_error_pct", "Tempo error (%)"),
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


def evaluate_excerpt(
    excerpt: GuitarSetExcerpt, audio_path: Path, work_dir: Path
) -> dict[str, float]:
    """Run the downstream pipeline on one excerpt and return its metrics.

    Keys: ``note_f1_raw`` (Basic Pitch output), ``note_f1_clean`` (after cleanup),
    ``beat_f`` (70 ms window), ``tempo_error_pct``, ``position_acc`` (full pipeline),
    ``position_acc_perfect_notes`` (fretboard fed the annotations) and note counts.
    """
    song = work_dir / excerpt.name
    decode_to_canonical(Path(audio_path), song / "audio" / "mix.flac")
    (song / "stems").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(song / "audio" / "mix.flac", song / "stems" / "guitar.flac")

    raw = transcribe_raw(song, guitar_source="guitar")
    groups = clean_notes(raw, STANDARD)
    cleaned = [note for group in groups for note in group.notes]
    raw_beats = detect_beats(song)
    grid = build_beat_grid(raw_beats, duration=excerpt.duration_sec)
    predicted = assign_positions(quantize(groups, grid), STANDARD)

    perfect_grid = build_beat_grid(
        RawBeats(excerpt.beats, excerpt.downbeats), duration=excerpt.duration_sec
    )
    perfect = assign_positions(quantize(truth_groups(excerpt.notes), perfect_grid), STANDARD)

    truth_notes = _truth_note_dicts(excerpt.notes)
    truth_positions = [(note.string, note.fret) for note in excerpt.notes]
    truth_beats = np.asarray(excerpt.beats, dtype=np.float64)
    detected = np.asarray(raw_beats.beats, dtype=np.float64)

    metrics = {
        "note_f1_raw": note_f1(truth_notes, raw),
        "note_f1_clean": note_f1(truth_notes, cleaned),
        "beat_f": float(mir_eval.beat.f_measure(truth_beats, detected)),
        "tempo_error_pct": tempo_error_pct(excerpt.tempo_bpm, raw_beats.beats),
        "position_acc": position_accuracy(truth_notes, truth_positions, predicted),
        "position_acc_perfect_notes": position_accuracy(truth_notes, truth_positions, perfect),
        "truth_notes": float(len(excerpt.notes)),
        "estimated_notes": float(len(cleaned)),
    }
    return {key: round(value, ROUND_DIGITS) for key, value in metrics.items()}


def evaluate_all(
    excerpts: list[GuitarSetExcerpt], audio_dir: Path, work_dir: Path | None = None
) -> dict[str, dict[str, float]]:
    """Evaluate excerpts and return per-excerpt metrics keyed by excerpt name.

    Audio files in ``audio_dir`` are named ``<excerpt>_mic.wav`` (mono microphone mixes
    shipped in ``audio_mono-mic.zip``).
    """
    results: dict[str, dict[str, float]] = {}
    with tempfile.TemporaryDirectory(prefix="tabstudio_guitarset_") as tmp:
        root = Path(tmp) if work_dir is None else work_dir
        for excerpt in excerpts:
            results[excerpt.name] = evaluate_excerpt(
                excerpt, audio_dir / f"{excerpt.name}_mic.wav", root
            )
    return results


def aggregate(results: dict[str, dict[str, float]]) -> dict[str, float]:
    """Return the mean of every metric across the evaluated excerpts."""
    if not results:
        return {}
    keys = sorted(next(iter(results.values())))
    return {
        key: round(float(np.mean([metrics[key] for metrics in results.values()])), ROUND_DIGITS)
        for key in keys
    }


def load_excerpts(annotation_dir: Path, limit: int = 30) -> list[GuitarSetExcerpt]:
    """Parse the selected subset of JAMS files from ``annotation_dir``."""
    names = sorted(path.stem for path in Path(annotation_dir).glob("*.jams"))
    return [
        parse_annotation(Path(annotation_dir) / f"{name}.jams")
        for name in select_subset(names, limit)
    ]


def render_section(results: dict[str, dict[str, float]]) -> str:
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
- Tempo error is measured against the annotated tempo (median detected beat interval).
- "comp" excerpts are steady chord accompaniment and "solo" excerpts are improvised melody.
  The beat tracker is reliable on comp (steady strumming) and commonly locks onto half or double
  tempo on solo (no percussion); see the per-kind means.
- The dataset is not in git: download `annotation.zip` and `audio_mono-mic.zip` from Zenodo
  record 3371780 into `eval_data/guitarset/` (`annotation/` and `audio_mono-mic/` folders).

"""


def replace_doc_section(document: str, section: str) -> str:
    """Replace the existing GuitarSet section with ``section``, keeping later sections."""
    start = document.index(SECTION_HEADING)
    match = _NEXT_SECTION.search(document, start + len(SECTION_HEADING))
    end = match.start() if match else len(document)
    return document[:start] + section + document[end:]
