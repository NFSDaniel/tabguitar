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
from tabstudio.bass_track import BassTrack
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
    assert len(clean_notes([RawNote(0.0, 0.10, 52, 0.8)], STANDARD)) == 1
    assert clean_notes([RawNote(0.0, 0.0999, 52, 0.8)], STANDARD) == []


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
    params = CleanupParams(harmonic_amplitude_ratio=0.5, drop_octave_ghosts=False)
    groups = clean_notes([_note(52, 0.8), _note(64, 0.4)], STANDARD, params)

    assert _midis(groups[0].notes) == [52, 64]


def test_quiet_octave_is_removed_by_the_harmonic_ratio() -> None:
    # 0.37 / 0.71 ~= 0.52 is below the shipped 0.6 ratio: the synth ramp ghost case.
    groups = clean_notes(
        [_note(60, 0.71), _note(72, 0.37)], STANDARD, CleanupParams(ghost_intervals=())
    )

    assert _midis(groups[0].notes) == [60]


@pytest.mark.parametrize("interval", [12, 19, 24])
def test_harmonic_intervals_remove_quiet_ghosts(interval: int) -> None:
    groups = clean_notes([_note(40, 0.8), _note(40 + interval, 0.3)], STANDARD)

    assert _midis(groups[0].notes) == [40]


def test_real_octave_of_comparable_amplitude_is_kept() -> None:
    groups = clean_notes(
        [_note(52, 0.75), _note(64, 0.7)], STANDARD, CleanupParams(drop_octave_ghosts=False)
    )

    assert _midis(groups[0].notes) == [52, 64]


def test_weaker_lower_note_does_not_remove_stronger_lower_note() -> None:
    groups = clean_notes(
        [_note(52, 0.3), _note(64, 0.9)], STANDARD, CleanupParams(drop_octave_ghosts=False)
    )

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

    groups = clean_notes(raw, STANDARD, CleanupParams(drop_semitone_neighbours=False))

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
    params = CleanupParams(harmonic_intervals=(), drop_octave_ghosts=False)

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


# Harmonic stacks and low-root recovery


def _bass(pitch_class: int, start: float = 0.0, end: float = 2.0, share: float = 0.5) -> BassTrack:
    """Build a bass track whose frames in ``[start, end)`` favour ``pitch_class``."""
    hop = 0.025
    chroma = np.zeros((int(end / hop) + 4, 12), dtype=np.float32)
    first = int(start / hop)
    last = int(end / hop)
    chroma[first:last] = (1.0 - share) / 11.0
    chroma[first:last, pitch_class] = share
    return BassTrack(hop_sec=hop, window_sec=0.0, chroma=chroma)


def test_loud_octave_and_twelfth_collapse_into_a_named_power_chord() -> None:
    raw = [_note(40, 0.3), _note(47, 0.3), _note(52, 0.9), _note(59, 0.8), _note(64, 0.7)]

    group = clean_notes(raw, STANDARD)[0]

    assert _midis(group.notes) == [40, 47, 52]
    assert group.chord_name == "E5"
    assert group.notes[2].amplitude == pytest.approx(0.9)


def test_stack_with_twelfth_only_collapses_to_root_and_fifth() -> None:
    raw = [_note(40, 0.4), _note(59, 0.5)]

    group = clean_notes(raw, STANDARD)[0]

    assert _midis(group.notes) == [40, 47]
    assert group.chord_name == "E5"


def test_collapse_can_be_disabled() -> None:
    raw = [_note(40, 0.3), _note(59, 0.5)]

    group = clean_notes(raw, STANDARD, CleanupParams(collapse_power_stacks=False))[0]

    assert _midis(group.notes) == [40, 59]


def test_non_stack_voicing_is_left_alone() -> None:
    raw = [_note(40, 0.4), _note(44, 0.4), _note(47, 0.4), _note(52, 0.9)]

    group = clean_notes(raw, STANDARD, bass=_bass(4))[0]

    assert _midis(group.notes) == [40, 44, 47, 52]
    assert group.chord_name is None


def test_octave_only_stack_without_fifth_is_not_collapsed() -> None:
    raw = [_note(40, 0.4), _note(52, 0.9)]

    group = clean_notes(raw, STANDARD, CleanupParams(drop_octave_ghosts=False))[0]

    assert _midis(group.notes) == [40, 52]


def test_quiet_low_note_alone_does_not_move_the_stack_down() -> None:
    # A raw note an octave below can be a subharmonic artefact of the note itself, so the
    # octave move needs the bass to confirm the lower root too (step 45).
    raw = [_note(52, 0.6), _note(59, 0.5), _note(40, 0.05, duration=0.02)]

    assert _midis(clean_notes(raw, STANDARD)[0].notes) == [52, 59]


def test_quiet_low_note_with_bass_confirmation_moves_the_stack_down() -> None:
    raw = [_note(52, 0.6), _note(59, 0.5), _note(40, 0.05, duration=0.02)]

    group = clean_notes(raw, STANDARD, bass=_bass(4))[0]

    assert _midis(group.notes) == [40, 47]
    assert group.chord_name == "E5"


def test_low_root_evidence_ignores_notes_far_from_the_onset() -> None:
    raw = [_note(52, 0.6, start=1.0), _note(40, 0.2, start=0.5)]

    groups = clean_notes(raw, STANDARD, bass=_bass(4))

    assert _midis(groups[-1].notes) == [52]


def test_stack_moves_down_when_the_bass_plays_its_pitch_class() -> None:
    raw = [_note(52, 0.6), _note(59, 0.5), _note(64, 0.4)]

    group = clean_notes(raw, STANDARD, bass=_bass(4))[0]

    assert _midis(group.notes) == [40, 47, 52]
    assert group.chord_name == "E5"


def test_high_riff_without_low_evidence_stays_put() -> None:
    raw = [_note(52, 0.6), _note(59, 0.5)]

    assert _midis(clean_notes(raw, STANDARD)[0].notes) == [52, 59]
    assert _midis(clean_notes(raw, STANDARD, bass=_bass(9))[0].notes) == [52, 59]
    assert _midis(clean_notes(raw, STANDARD, bass=_bass(4, share=0.1))[0].notes) == [52, 59]


def test_stack_above_the_root_limit_is_not_lowered() -> None:
    solo = [_note(64, 0.6), _note(71, 0.5), _note(52, 0.5, start=0.5)]

    groups = clean_notes(solo, STANDARD, bass=_bass(4))

    assert _midis(groups[0].notes) == [64, 71]


def test_stack_is_not_lowered_below_the_lowest_string() -> None:
    raw = [_note(45, 0.6), _note(52, 0.5)]

    group = clean_notes(raw, STANDARD, bass=_bass(9))[0]

    assert _midis(group.notes) == [45, 52]


def test_drop_tuning_allows_a_lower_root() -> None:
    raw = [_note(50, 0.6), _note(57, 0.5)]

    group = clean_notes(raw, DROPD, bass=_bass(2))[0]

    assert _midis(group.notes) == [38, 45]
    assert group.chord_name == "D5"


def test_single_note_needs_low_context_to_follow_the_bass() -> None:
    lonely = [_note(52, 0.6)]
    riff = [_note(40, 0.5, start=0.2), _note(47, 0.5, start=0.2), _note(40, 0.5, start=0.4)]
    riff += [_note(47, 0.5, start=0.4), _note(52, 0.6, start=0.3)]
    bass = _bass(4)

    assert _midis(clean_notes(lonely, STANDARD, bass=bass)[0].notes) == [52]
    in_context = clean_notes(riff, STANDARD, bass=bass)
    assert [group.notes[0].midi for group in in_context] == [40, 40, 40]


def test_single_note_with_a_raw_low_note_needs_the_bass_to_move_down() -> None:
    raw = [_note(52, 0.6), _note(40, 0.04)]

    assert _midis(clean_notes(raw, STANDARD)[0].notes) == [52]
    assert _midis(clean_notes(raw, STANDARD, bass=_bass(4))[0].notes) == [40]


def test_low_root_recovery_can_be_disabled() -> None:
    raw = [_note(52, 0.6), _note(59, 0.5)]
    params = CleanupParams(recover_low_root=False)

    assert _midis(clean_notes(raw, STANDARD, params, bass=_bass(4))[0].notes) == [52, 59]


def test_bass_track_reports_the_dominant_pitch_class_around_a_time() -> None:
    track = _bass(7, start=1.0, end=2.0, share=0.6)

    found = track.dominant_pitch_class(1.5)

    assert found is not None
    assert found[0] == 7
    assert found[1] == pytest.approx(0.6, abs=0.01)
    assert track.dominant_pitch_class(5.0) is None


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


# Junk filters: fragments, blips, octave ghosts


def test_register_filter_drops_notes_below_the_lowest_string_and_above_the_top() -> None:
    raw = [_note(31), _note(22), _note(40, start=1.0), _note(86, start=2.0), _note(87, start=3.0)]

    assert [midi for g in clean_notes(raw, STANDARD) for midi in _midis(g.notes)] == [40, 86]


def test_octave_at_the_same_onset_is_kept_by_default() -> None:
    # The default ghost intervals hold only the twelfth: on real recordings an octave dyad
    # is a played interval and dropping it cost more true notes than it removed ghosts.
    groups = clean_notes([_note(40, 0.5), _note(52, 0.9)], STANDARD)

    assert _midis(groups[0].notes) == [40, 52]


def test_configured_octave_ghost_intervals_drop_a_louder_octave_at_the_same_onset() -> None:
    params = CleanupParams(ghost_intervals=(12, 19, 24))

    groups = clean_notes([_note(40, 0.5), _note(52, 0.9)], STANDARD, params)

    assert _midis(groups[0].notes) == [40]


def test_configured_octave_ghost_intervals_drop_an_octave_with_a_later_onset() -> None:
    params = CleanupParams(ghost_intervals=(12, 19, 24))

    groups = clean_notes([_note(43, 0.6, start=1.0), _note(55, 0.7, start=1.04)], STANDARD, params)

    assert len(groups) == 1
    assert _midis(groups[0].notes) == [43]


def test_octave_ghost_far_from_the_onset_is_kept_when_the_root_is_gone() -> None:
    raw = [_note(43, 0.6, start=1.0, duration=0.3), _note(55, 0.7, start=2.0)]

    assert [midi for g in clean_notes(raw, STANDARD) for midi in _midis(g.notes)] == [43, 55]


def test_power_chord_with_octave_is_not_treated_as_a_ghost() -> None:
    groups = clean_notes([_note(45, 0.7), _note(52, 0.7), _note(57, 0.6)], STANDARD)

    assert _midis(groups[0].notes) == [45, 52, 57]
    assert groups[0].chord_name == "A5"


def test_quiet_twelfth_over_a_single_note_is_dropped_but_a_loud_one_is_a_stack() -> None:
    quiet = clean_notes([_note(40, 0.8), _note(59, 0.4)], STANDARD)
    loud = clean_notes([_note(40, 0.4), _note(59, 0.5)], STANDARD)

    assert _midis(quiet[0].notes) == [40]
    assert _midis(loud[0].notes) == [40, 47]


def test_quiet_octave_while_the_root_rings_is_kept_by_default() -> None:
    # A note that starts later than its lower neighbour is a played note, so the ringing
    # window is off by default (step 45: it deleted real octave lines on GuitarSet).
    raw = [_note(45, 0.6, start=1.0, duration=1.5), _note(57, 0.3, start=1.3, duration=0.4)]

    groups = clean_notes(raw, STANDARD)

    assert [_midis(g.notes) for g in groups] == [[45], [57]]


def test_configured_ring_window_drops_a_quiet_octave_while_the_root_rings() -> None:
    raw = [_note(45, 0.6, start=1.0, duration=1.5), _note(57, 0.3, start=1.3, duration=0.4)]
    params = CleanupParams(ghost_intervals=(12, 19, 24))

    groups = clean_notes(raw, STANDARD, params)

    assert [_midis(g.notes) for g in groups] == [[45]]


def test_loud_octave_after_the_root_is_kept_as_a_real_note() -> None:
    raw = [_note(45, 0.6, start=1.0, duration=1.5), _note(57, 0.7, start=1.3, duration=0.4)]

    assert [midi for g in clean_notes(raw, STANDARD) for midi in _midis(g.notes)] == [45, 57]


def test_ghost_rule_can_be_disabled() -> None:
    groups = clean_notes(
        [_note(40, 0.5), _note(52, 0.9)], STANDARD, CleanupParams(drop_octave_ghosts=False)
    )

    assert _midis(groups[0].notes) == [40, 52]


def test_short_weak_isolated_blip_is_dropped() -> None:
    raw = [_note(40, 0.7, start=0.0), _note(76, 0.3, start=1.0, duration=0.07)]

    assert [_midis(g.notes) for g in clean_notes(raw, STANDARD)] == [[40]]


def test_short_loud_note_below_the_duration_floor_is_dropped() -> None:
    assert clean_notes([_note(76, 0.6, duration=0.07)], STANDARD) == []


def test_short_weak_note_that_recurs_is_a_tremolo_and_stays() -> None:
    raw = [_note(52, 0.3, start=0.1 * i, duration=0.07) for i in range(4)]
    params = CleanupParams(min_duration_sec=0.02)

    assert len(clean_notes(raw, STANDARD, params)) == 4


def test_short_but_loud_note_is_not_a_blip() -> None:
    params = CleanupParams(min_duration_sec=0.02)

    assert len(clean_notes([_note(76, 0.6, duration=0.07)], STANDARD, params)) == 1


def test_blip_rule_can_be_disabled() -> None:
    params = CleanupParams(min_duration_sec=0.02, drop_blips=False)

    assert len(clean_notes([_note(76, 0.3, duration=0.07)], STANDARD, params)) == 1


def test_short_fragment_before_a_longer_note_of_the_same_pitch_is_merged_into_it() -> None:
    raw = [
        _note(45, 0.3, start=1.0, duration=0.12),
        _note(45, 0.5, start=1.06, duration=1.2),
    ]

    groups = clean_notes(raw, STANDARD)

    assert len(groups) == 1
    note = groups[0].notes[0]
    assert (note.start, note.end) == pytest.approx((1.0, 2.26))
    assert note.amplitude == pytest.approx(0.5)


def test_far_fragment_only_disappears_and_the_long_note_keeps_its_onset() -> None:
    raw = [
        _note(45, 0.3, start=1.0, duration=0.12),
        _note(45, 0.5, start=1.15, duration=1.2),
    ]

    groups = clean_notes(raw, STANDARD)

    assert [group.t for group in groups] == pytest.approx([1.15])


def test_semitone_side_lobe_of_a_louder_simultaneous_note_is_dropped() -> None:
    groups = clean_notes([_note(45, 0.8), _note(46, 0.5)], STANDARD)

    assert _midis(groups[0].notes) == [45]


def test_far_high_partial_at_the_onset_of_a_louder_note_is_dropped() -> None:
    groups = clean_notes([_note(40, 0.8), _note(74, 0.5), _note(78, 0.45)], STANDARD)

    assert _midis(groups[0].notes) == [40]


def test_octave_that_arrives_just_before_its_louder_root_is_dropped_when_configured() -> None:
    raw = [_note(57, 0.3, start=0.9, duration=0.4), _note(45, 0.8, start=1.0)]
    params = CleanupParams(ghost_intervals=(12, 19, 24))

    assert [_midis(g.notes) for g in clean_notes(raw, STANDARD, params)] == [[45]]


def test_fragment_rule_can_be_disabled() -> None:
    raw = [
        _note(45, 0.3, start=1.0, duration=0.12),
        _note(45, 0.5, start=1.06, duration=1.2),
    ]

    groups = clean_notes(raw, STANDARD, CleanupParams(drop_fragments=False, drop_blips=False))

    assert len(groups) == 2
