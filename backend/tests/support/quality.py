"""Synthetic quality evaluation: fixtures with ground truth and the metrics computed on them.

The guitar audio of each fixture is written directly as ``stems/guitar.flac`` of a temporary
song folder, so Demucs is bypassed (ADR-0002: the synthetic stem is near-mute after separation).
The numbers therefore measure the downstream algorithms only: Basic Pitch transcription,
cleanup, beat tracking, quantization and fretboard assignment.
"""

from __future__ import annotations

import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mir_eval.beat
import mir_eval.transcription as mir_transcription
import numpy as np
from tabstudio.audio_io import write_flac
from tabstudio.beats import RawBeats, build_beat_grid, detect_beats
from tabstudio.cleanup import NoteGroup, clean_notes
from tabstudio.fretboard import assign_positions
from tabstudio.quantize import quantize
from tabstudio.song_model import TUNINGS, Measure, Tuning
from tabstudio.transcription import RawNote, transcribe_raw
from tests.support.synth import render

SR = 44100
STANDARD = Tuning("standard", TUNINGS["standard"])
ONSET_TOLERANCE_SEC = 0.05
ROUND_DIGITS = 4

# Absolute thresholds (plan.md step 22); keys are "<fixture>.<metric>".
THRESHOLDS: dict[str, float] = {
    "clean.note_f1": 0.9,
    "distorted.note_f1": 0.7,
    "clean.beat_f": 0.9,
    "distorted.beat_f": 0.9,
    "ramp.beat_f": 0.9,
}

# A placed fixture note: (bar, pos16, dur16, string, fret). The MIDI pitch follows from the tuning.
PlacedNote = tuple[int, int, int, int, int]

_CLEAN_BARS: list[list[tuple[int, int, int, int]]] = [
    [(0, 4, 2, 1), (4, 2, 2, 3), (6, 2, 1, 0), (8, 4, 1, 1), (12, 4, 1, 3)],
    [(0, 2, 1, 5), (2, 2, 1, 3), (4, 4, 1, 0), (8, 2, 2, 3), (10, 2, 2, 1), (12, 4, 2, 3)],
    [(0, 4, 1, 0), (4, 4, 1, 3), (8, 2, 1, 5), (10, 2, 1, 7), (12, 4, 1, 8)],
    [(0, 2, 1, 3), (2, 2, 1, 1), (4, 4, 1, 0), (8, 4, 2, 3), (12, 4, 2, 1)],
    [(0, 4, 3, 2), (4, 4, 2, 3), (8, 2, 1, 0), (10, 2, 1, 1), (12, 4, 1, 3)],
]

# E-minor power-chord riff: (root string, root fret) per eighth note, with the fifth on the next
# string two frets higher (shape 0-2 on strings 6-5, or 5-7 on strings 5-4).
_RIFF_BAR: list[tuple[int, int]] = [(6, 0), (6, 0), (6, 3), (6, 0), (6, 5), (6, 0), (6, 3), (5, 5)]
_RIFF_LAST_BAR: list[tuple[int, int]] = [
    (6, 0),
    (6, 0),
    (6, 3),
    (6, 0),
    (5, 5),
    (5, 5),
    (6, 5),
    (6, 0),
]

_RAMP_MOTIF: list[tuple[int, int]] = [(3, 2), (2, 1), (1, 0), (2, 3), (1, 3), (2, 1)]


@dataclass(frozen=True)
class Fixture:
    """A synthetic song: render spec, notes with string/fret ground truth and a label."""

    name: str
    spec: dict[str, Any]
    positions: tuple[tuple[int, int], ...]


def _spec(
    placed: Sequence[PlacedNote],
    *,
    start_bpm: float,
    end_bpm: float,
    n_bars: int,
    distortion: float,
) -> dict[str, Any]:
    """Build a synth spec from placed notes (MIDI derived from the standard tuning)."""
    notes = [
        (bar, pos, dur, STANDARD.midi[string - 1] + fret) for bar, pos, dur, string, fret in placed
    ]
    return {
        "start_bpm": start_bpm,
        "end_bpm": end_bpm,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": n_bars,
        "notes": notes,
        "distortion": distortion,
    }


def _make(name: str, placed: Sequence[PlacedNote], **kwargs: Any) -> Fixture:
    """Create a fixture whose positions follow the order of ``placed`` (= the spec note order)."""
    spec = _spec(placed, **kwargs)
    return Fixture(name, spec, tuple((string, fret) for *_, string, fret in placed))


def clean_fixture() -> Fixture:
    """Return a single-note melody in 4/4 at 100 BPM (5 bars) in first position."""
    placed: list[PlacedNote] = [
        (bar, pos, dur, string, fret)
        for bar, pattern in enumerate(_CLEAN_BARS)
        for pos, dur, string, fret in pattern
    ]
    return _make(
        "clean", placed, start_bpm=100.0, end_bpm=100.0, n_bars=len(_CLEAN_BARS), distortion=0.0
    )


def distorted_fixture() -> Fixture:
    """Return a four-bar power-chord riff at 110 BPM through a strong tanh waveshaper."""
    placed: list[PlacedNote] = []
    for bar in range(4):
        riff = _RIFF_LAST_BAR if bar == 3 else _RIFF_BAR
        for step, (string, fret) in enumerate(riff):
            placed.append((bar, step * 2, 2, string, fret))
            placed.append((bar, step * 2, 2, string - 1, fret + 2))
    return _make("distorted", placed, start_bpm=110.0, end_bpm=110.0, n_bars=4, distortion=6.0)


def ramp_fixture() -> Fixture:
    """Return a 24-bar 4/4 tempo ramp from 100 to 130 BPM carrying a slow single-note motif."""
    placed: list[PlacedNote] = []
    for bar in range(24):
        for half in range(2):
            string, fret = _RAMP_MOTIF[(bar * 2 + half) % len(_RAMP_MOTIF)]
            placed.append((bar, half * 8, 4, string, fret))
    return _make("ramp", placed, start_bpm=100.0, end_bpm=130.0, n_bars=24, distortion=0.0)


def all_fixtures() -> list[Fixture]:
    """Return the three synthetic fixtures in reporting order."""
    return [clean_fixture(), distorted_fixture(), ramp_fixture()]


def _midi_to_hz(midi: np.ndarray) -> np.ndarray:
    """Convert MIDI pitches to Hz with A4 = 440 Hz."""
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def note_f1(truth_notes: Sequence[dict[str, Any]], estimated: Sequence[RawNote]) -> float:
    """Return note F1 with onset tolerance 50 ms and exact pitch (offsets are ignored)."""
    ref_intervals = np.array([[n["t_onset"], n["t_offset"]] for n in truth_notes]).reshape(-1, 2)
    ref_pitches = _midi_to_hz(np.array([n["midi"] for n in truth_notes], dtype=float))
    est_intervals = np.array([[n.start, n.end] for n in estimated], dtype=float).reshape(-1, 2)
    est_pitches = _midi_to_hz(np.array([n.midi for n in estimated], dtype=float))
    _, _, f1, _ = mir_transcription.precision_recall_f1_overlap(
        ref_intervals,
        ref_pitches,
        est_intervals,
        est_pitches,
        onset_tolerance=ONSET_TOLERANCE_SEC,
        pitch_tolerance=50.0,
        offset_ratio=None,
    )
    return float(f1)


def position_accuracy(
    truth_notes: Sequence[dict[str, Any]],
    truth_positions: Sequence[tuple[int, int]],
    measures: Sequence[Measure],
) -> float:
    """Return the share of truth notes placed on the right string and fret.

    A truth note counts when an unused predicted note has the same MIDI pitch and an onset
    within 50 ms; it is correct when that note's string and fret equal the truth. Missed
    notes count as wrong, so the value also reflects transcription errors.
    """
    predicted = [note for measure in measures for event in measure.events for note in event.notes]
    used = [False] * len(predicted)
    correct = 0
    for truth, (string, fret) in zip(truth_notes, truth_positions, strict=True):
        for index, note in enumerate(predicted):
            if used[index] or note.midi != truth["midi"]:
                continue
            if abs(note.t_onset - truth["t_onset"]) > ONSET_TOLERANCE_SEC:
                continue
            used[index] = True
            correct += note.string == string and note.fret == fret
            break
    return correct / len(truth_notes)


def _stereo(mono: np.ndarray) -> np.ndarray:
    """Duplicate a mono signal into two channels."""
    return np.stack([mono, mono], axis=1)


def evaluate_fixture(fixture: Fixture, work_dir: Path) -> dict[str, float]:
    """Run the downstream pipeline on one fixture and return its metrics.

    Keys: ``note_f1`` (after cleanup), ``note_f1_raw`` (Basic Pitch output), ``beat_f``
    (70 ms window), ``position_acc`` (full pipeline) and ``position_acc_perfect_notes``
    (fretboard fed with the ground-truth notes and beat grid).
    """
    stems, truth = render(fixture.spec, SR)
    song = work_dir / fixture.name
    write_flac(song / "stems" / "guitar.flac", _stereo(stems["guitar"]), SR)
    mix = stems["guitar"] + stems["drums"]
    peak = float(np.max(np.abs(mix)))
    if peak > 1.0:
        mix = mix / peak
    write_flac(song / "audio" / "mix.flac", _stereo(mix), SR)

    truth_notes: list[dict[str, Any]] = truth["notes"]
    truth_beats = np.asarray(truth["beats"], dtype=np.float64)
    duration = float(truth["duration_sec"])

    raw = transcribe_raw(song, guitar_source="guitar")
    groups = clean_notes(raw, STANDARD)
    cleaned = [note for group in groups for note in group.notes]
    raw_beats = detect_beats(song)
    detected = np.asarray(raw_beats.beats, dtype=np.float64)
    grid = build_beat_grid(raw_beats, duration=duration)
    predicted = assign_positions(quantize(groups, grid), STANDARD)

    perfect_groups = _truth_groups(truth_notes)
    perfect_grid = build_beat_grid(
        RawBeats(tuple(truth["beats"]), tuple(truth["downbeats"])), duration=duration
    )
    perfect = assign_positions(quantize(perfect_groups, perfect_grid), STANDARD)

    metrics = {
        "note_f1": note_f1(truth_notes, cleaned),
        "note_f1_raw": note_f1(truth_notes, raw),
        "beat_f": float(mir_eval.beat.f_measure(truth_beats, detected)),
        "position_acc": position_accuracy(truth_notes, fixture.positions, predicted),
        "position_acc_perfect_notes": position_accuracy(truth_notes, fixture.positions, perfect),
    }
    return {key: round(value, ROUND_DIGITS) for key, value in metrics.items()}


def _truth_groups(truth_notes: Sequence[dict[str, Any]]) -> list[NoteGroup]:
    """Build note groups straight from the ground truth, one group per onset time."""
    by_onset: dict[float, list[RawNote]] = {}
    for note in truth_notes:
        by_onset.setdefault(float(note["t_onset"]), []).append(
            RawNote(note["t_onset"], note["t_offset"], int(note["midi"]), 0.8)
        )
    return [
        NoteGroup(t=t, notes=tuple(sorted(notes, key=lambda n: n.midi)), chord_name=None)
        for t, notes in sorted(by_onset.items())
    ]


def evaluate_all() -> dict[str, float]:
    """Evaluate every fixture and return metrics keyed ``"<fixture>.<metric>"``."""
    results: dict[str, float] = {}
    with tempfile.TemporaryDirectory(prefix="tabstudio_eval_") as tmp:
        for fixture in all_fixtures():
            for metric, value in evaluate_fixture(fixture, Path(tmp)).items():
                results[f"{fixture.name}.{metric}"] = value
    return results
