"""Tests for tabstudio.cleanup: rule-by-rule checks on hand-built notes, plus slow end-to-end checks.

Fast tests build ``RawNote`` lists directly. The two slow tests run the real offline
Basic Pitch ONNX model on the synthetic melody and check F1 and octave-ghost removal.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mir_eval.transcription as mir_transcription
import numpy as np
import pytest
from tabstudio.audio_io import write_flac
from tabstudio.cleanup import CleanupParams, clean_notes
from tabstudio.song_model import TUNINGS, Tuning
from tabstudio.transcription import RawNote, transcribe_raw
from tests.support.synth import render

SR = 44100
STANDARD = Tuning("standard", TUNINGS["standard"])
DROPD = Tuning("dropd", TUNINGS["dropd"])


def _note(midi: int, amplitude: float = 0.8, start: float = 0.0, duration: float = 0.5) -> RawNote:
    """Build a raw note that lasts ``duration`` seconds from ``start``."""
    return RawNote(start=start, end=start + duration, midi=midi, amplitude=amplitude)


def _midis(notes: tuple[RawNote, ...] | list[RawNote]) -> list[int]:
    return [note.midi for note in notes]


# Rule interactions


def test_power_chord_root_is_the_lowest_pitch_not_the_first_onset() -> None:
    groups = clean_notes([_note(47, start=0.0), _note(40, start=0.02)], STANDARD)

    assert groups[0].chord_name == "E5"


def test_power_chord_is_named_after_harmonic_removal() -> None:
    raw = [_note(40), _note(47), _note(64, amplitude=0.2)]

    groups = clean_notes(raw, STANDARD)

    assert groups[0].chord_name == "E5"
    assert _midis(groups[0].notes) == [40, 47]


def test_power_chord_is_named_before_the_cap() -> None:
    raw = [_note(40), _note(47), _note(52), _note(45, amplitude=0.3)]

    groups = clean_notes(raw, STANDARD, CleanupParams(max_notes_per_group=3))

    assert _midis(groups[0].notes) == [40, 47, 52]
    assert groups[0].chord_name is None


def test_harmonics_are_only_judged_within_one_group() -> None:
    raw = [_note(40, start=0.0), _note(52, amplitude=0.2, start=1.0)]

    groups = clean_notes(raw, STANDARD)

    assert [_midis(group.notes) for group in groups] == [[40], [52]]


def test_discarded_notes_do_not_anchor_a_group() -> None:
    raw = [
        _note(40, start=0.0, duration=0.01),
        _note(47, start=0.02),
        _note(52, start=0.05),
    ]

    groups = clean_notes(raw, STANDARD)

    assert len(groups) == 1
    assert groups[0].t == 0.02
    assert _midis(groups[0].notes) == [47, 52]


# Edge cases


def test_empty_input_gives_no_groups() -> None:
    assert clean_notes([], STANDARD) == []


def test_single_note_forms_one_group() -> None:
    groups = clean_notes([_note(52)], STANDARD)

    assert len(groups) == 1
    assert groups[0].t == 0.0
    assert groups[0].notes == (_note(52),)
    assert groups[0].chord_name is None


def test_identical_duplicate_notes_stay_in_one_group() -> None:
    groups = clean_notes([_note(52), _note(52)], STANDARD)

    assert len(groups) == 1
    assert _midis(groups[0].notes) == [52, 52]


def test_clean_notes_is_deterministic() -> None:
    raw = [_note(40, 0.9), _note(47, 0.7, start=0.5), _note(52, 0.4, start=0.5)]

    assert clean_notes(raw, STANDARD) == clean_notes(raw, STANDARD)


def test_inputs_are_not_mutated() -> None:
    raw = [_note(64, 0.39), _note(52, 0.8), _note(40, 0.9, start=1.0)]
    snapshot = list(raw)

    clean_notes(raw, STANDARD)

    assert raw == snapshot


# Rule 1: register


@pytest.mark.parametrize(
    ("tuning", "midi", "kept"),
    [
        (STANDARD, 40, True),
        (STANDARD, 39, False),
        (STANDARD, 86, True),
        (STANDARD, 87, False),
        (STANDARD, 38, False),
        (DROPD, 38, True),
        (DROPD, 37, False),
        (DROPD, 86, True),
        (DROPD, 87, False),
    ],
)
def test_register_bounds_are_inclusive(tuning: Tuning, midi: int, kept: bool) -> None:
    groups = clean_notes([_note(midi)], tuning)

    assert bool(groups) is kept


def test_d2_is_kept_in_dropd_and_removed_in_standard() -> None:
    assert _midis(clean_notes([_note(38)], DROPD)[0].notes) == [38]
    assert clean_notes([_note(38)], STANDARD) == []


# Rule 2: quality thresholds


def test_duration_threshold_is_inclusive() -> None:
    assert len(clean_notes([RawNote(0.0, 0.06, 52, 0.8)], STANDARD)) == 1
    assert clean_notes([RawNote(0.0, 0.0599, 52, 0.8)], STANDARD) == []


def test_amplitude_threshold_is_inclusive() -> None:
    assert len(clean_notes([_note(52, amplitude=0.1)], STANDARD)) == 1
    assert clean_notes([_note(52, amplitude=0.0999)], STANDARD) == []


# Rule 3: grouping by onset


def test_onsets_exactly_one_window_apart_are_grouped() -> None:
    groups = clean_notes([_note(52, start=0.0), _note(55, start=0.03)], STANDARD)

    assert len(groups) == 1
    assert _midis(groups[0].notes) == [52, 55]


def test_onsets_just_beyond_window_are_separate() -> None:
    groups = clean_notes([_note(52, start=0.0), _note(55, start=0.031)], STANDARD)

    assert len(groups) == 2


def test_group_window_is_measured_from_the_first_onset() -> None:
    raw = [_note(52, start=0.0), _note(55, start=0.025), _note(57, start=0.05)]

    groups = clean_notes(raw, STANDARD)

    assert [g.t for g in groups] == [0.0, 0.05]
    assert _midis(groups[0].notes) == [52, 55]
    assert _midis(groups[1].notes) == [57]


def test_group_time_is_the_earliest_onset() -> None:
    groups = clean_notes([_note(55, start=0.02), _note(52, start=0.0)], STANDARD)

    assert len(groups) == 1
    assert groups[0].t == 0.0


# Rule 4: false harmonics


def test_octave_ghost_under_louder_note_is_removed() -> None:
    groups = clean_notes([_note(52, 0.8), _note(64, 0.39)], STANDARD)

    assert _midis(groups[0].notes) == [52]


def test_ghost_exactly_at_ratio_is_kept() -> None:
    groups = clean_notes([_note(52, 0.8), _note(64, 0.4)], STANDARD)

    assert _midis(groups[0].notes) == [52, 64]


@pytest.mark.parametrize("interval", [12, 19, 24])
def test_harmonic_intervals_remove_quiet_ghosts(interval: int) -> None:
    groups = clean_notes([_note(40, 0.8), _note(40 + interval, 0.3)], STANDARD)

    assert _midis(groups[0].notes) == [40]


def test_real_octave_of_comparable_amplitude_is_kept() -> None:
    groups = clean_notes([_note(52, 0.75), _note(64, 0.7)], STANDARD)

    assert _midis(groups[0].notes) == [52, 64]


def test_weaker_lower_note_does_not_remove_stronger_lower_note() -> None:
    groups = clean_notes([_note(52, 0.3), _note(64, 0.9)], STANDARD)

    assert _midis(groups[0].notes) == [52, 64]


def test_harmonic_removal_then_power_chord_naming() -> None:
    raw = [_note(40, 0.8), _note(47, 0.8), _note(52, 0.2)]

    groups = clean_notes(raw, STANDARD)

    assert len(groups) == 1
    assert _midis(groups[0].notes) == [40, 47]
    assert groups[0].chord_name == "E5"


# Rule 5: power chords


@pytest.mark.parametrize(
    ("midis", "expected"),
    [
        ((40, 47), "E5"),
        ((40, 47, 52), "E5"),
        ((42, 49), "F#5"),
        ((48, 55), "C5"),
        ((40, 44), None),
        ((40,), None),
        ((40, 47, 50), None),
        ((40, 47, 45), None),
    ],
)
def test_power_chord_naming(midis: tuple[int, ...], expected: str | None) -> None:
    groups = clean_notes([_note(midi) for midi in midis], STANDARD)

    assert len(groups) == 1
    assert groups[0].chord_name == expected


# Rule 6: cap


def test_cap_keeps_the_strongest_notes_in_midi_order() -> None:
    amplitudes = [0.5, 0.6, 0.7, 0.8, 0.9, 0.85, 0.75, 0.65]
    raw = [_note(40 + i, amp) for i, amp in enumerate(amplitudes)]

    groups = clean_notes(raw, STANDARD)

    assert _midis(groups[0].notes) == [42, 43, 44, 45, 46, 47]


def test_cap_ties_prefer_the_lower_midi() -> None:
    raw = [_note(41 + i, 0.8) for i in range(7)]

    groups = clean_notes(raw, STANDARD)

    assert _midis(groups[0].notes) == [41, 42, 43, 44, 45, 46]


# Ordering and parameters


def test_groups_are_sorted_by_time() -> None:
    raw = [_note(52, start=1.0), _note(55, start=0.0), _note(57, start=0.5)]

    groups = clean_notes(raw, STANDARD)

    assert [g.t for g in groups] == [0.0, 0.5, 1.0]


def test_notes_inside_a_group_are_sorted_by_midi() -> None:
    groups = clean_notes([_note(57), _note(52)], STANDARD)

    assert _midis(groups[0].notes) == [52, 57]


def test_min_amplitude_parameter_is_applied() -> None:
    params = CleanupParams(min_amplitude=0.5)

    assert clean_notes([_note(52, 0.4)], STANDARD, params) == []
    assert len(clean_notes([_note(52, 0.5)], STANDARD, params)) == 1


def test_empty_harmonic_intervals_keep_ghosts() -> None:
    params = CleanupParams(harmonic_intervals=())

    groups = clean_notes([_note(52, 0.8), _note(64, 0.3)], STANDARD, params)

    assert _midis(groups[0].notes) == [52, 64]


def test_max_notes_parameter_is_applied() -> None:
    params = CleanupParams(max_notes_per_group=2)
    raw = [_note(40, 0.6), _note(42, 0.9), _note(44, 0.8)]

    groups = clean_notes(raw, STANDARD, params)

    assert _midis(groups[0].notes) == [42, 44]


def test_power_chord_intervals_parameter_is_applied() -> None:
    params = CleanupParams(power_chord_intervals=(7,))

    groups = clean_notes([_note(40), _note(47), _note(52)], STANDARD, params)

    assert groups[0].chord_name is None


# Slow tests with the real Basic Pitch model

_MELODY_BARS: list[list[tuple[int, int, int]]] = [
    [(0, 4, 60), (4, 2, 62), (6, 2, 64), (8, 4, 65), (12, 4, 67)],
    [(0, 2, 69), (2, 2, 67), (4, 4, 64), (8, 2, 62), (10, 2, 60), (12, 4, 62)],
    [(0, 4, 64), (4, 4, 67), (8, 2, 69), (10, 2, 71), (12, 4, 72)],
    [(0, 2, 67), (2, 2, 65), (4, 4, 64), (8, 4, 62), (12, 4, 60)],
    [(0, 4, 57), (4, 4, 62), (8, 2, 64), (10, 2, 65), (12, 4, 67)],
]


def _melody_spec() -> dict[str, Any]:
    """Return the same 5-bar monophonic melody in 4/4 at 100 BPM (12 s) as test_transcription."""
    notes = [
        (bar, pos, dur, midi)
        for bar, pattern in enumerate(_MELODY_BARS)
        for pos, dur, midi in pattern
    ]
    return {
        "start_bpm": 100.0,
        "end_bpm": 100.0,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": len(_MELODY_BARS),
        "notes": notes,
        "distortion": 0.0,
    }


def _midi_to_hz(midi: np.ndarray) -> np.ndarray:
    """Convert MIDI pitches to Hz with A4 = 440 Hz."""
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def _f1(truth_notes: list[dict[str, Any]], estimated: list[RawNote]) -> tuple[float, float, float]:
    """Return (F1, precision, recall) with onset tolerance 50 ms and exact pitch."""
    ref_intervals = np.array([[n["t_onset"], n["t_offset"]] for n in truth_notes]).reshape(-1, 2)
    ref_pitches = _midi_to_hz(np.array([n["midi"] for n in truth_notes], dtype=float))
    est_intervals = np.array([[n.start, n.end] for n in estimated], dtype=float).reshape(-1, 2)
    est_pitches = _midi_to_hz(np.array([n.midi for n in estimated], dtype=float))
    precision, recall, f1, _ = mir_transcription.precision_recall_f1_overlap(
        ref_intervals,
        ref_pitches,
        est_intervals,
        est_pitches,
        onset_tolerance=0.05,
        pitch_tolerance=50.0,
        offset_ratio=None,
    )
    return float(f1), float(precision), float(recall)


def _is_octave_ghost(note: RawNote, truth_notes: list[dict[str, Any]]) -> bool:
    """Return True for a quiet note one or two octaves above a real note with a close onset."""
    return note.amplitude < 0.4 and any(
        abs(note.start - truth["t_onset"]) <= 0.05 and (note.midi - truth["midi"]) in (12, 24)
        for truth in truth_notes
    )


@pytest.fixture(scope="module")
def real_raw_notes(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[list[RawNote], list[dict[str, Any]]]:
    """Transcribe the synthetic melody once with the real model; return raw notes and truth."""
    stems, truth = render(_melody_spec(), SR)
    song = tmp_path_factory.mktemp("cleanup_real") / "song"
    _write_stem(song / "stems" / "guitar.flac", stems["guitar"])
    raw = transcribe_raw(song, guitar_source="guitar")
    return raw, truth["notes"]


def _write_stem(path: Path, samples: np.ndarray) -> None:
    """Write a mono signal as a stereo FLAC stem, creating parent folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_flac(path, np.stack([samples, samples], axis=1), SR)


@pytest.mark.slow
def test_real_model_cleanup_keeps_the_melody(
    real_raw_notes: tuple[list[RawNote], list[dict[str, Any]]],
) -> None:
    raw, truth_notes = real_raw_notes

    groups = clean_notes(raw, STANDARD)
    cleaned = [note for group in groups for note in group.notes]
    f1, precision, recall = _f1(truth_notes, cleaned)

    message = f"F1={f1:.3f} precision={precision:.3f} recall={recall:.3f}"
    assert f1 >= 0.9, message
    assert recall >= 0.95, message


@pytest.mark.slow
def test_real_model_octave_ghosts_are_removed(
    real_raw_notes: tuple[list[RawNote], list[dict[str, Any]]],
) -> None:
    raw, truth_notes = real_raw_notes
    ghosts = [note for note in raw if _is_octave_ghost(note, truth_notes)]
    assert ghosts, "raw transcription has no octave ghosts, so the test would not be meaningful"

    groups = clean_notes(raw, STANDARD)
    surviving = {(note.start, note.midi) for group in groups for note in group.notes}
    survivors = [(g.start, g.midi) for g in ghosts if (g.start, g.midi) in surviving]

    assert not survivors, f"octave ghosts survived cleanup: {survivors}"
