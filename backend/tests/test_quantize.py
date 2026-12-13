"""Tests for tabstudio.quantize: sixteenth positions, durations, rests and merging."""

from __future__ import annotations

import itertools
import statistics

import pytest
from tabstudio.beats import BeatGrid
from tabstudio.cleanup import NoteGroup
from tabstudio.quantize import QMeasure, QNote, quantize
from tabstudio.song_model import ALLOWED_DUR16, Beat
from tabstudio.transcription import RawNote


def _grid_from_times(times: list[float], bpb: int) -> BeatGrid:
    """Return a grid whose beats are at ``times``."""
    beats = tuple(Beat(t=t, downbeat=k % bpb == 0, extrapolated=False) for k, t in enumerate(times))
    tempo = 60.0 / statistics.median(b - a for a, b in itertools.pairwise(times))
    return BeatGrid(beats_per_bar=bpb, beats=beats, tempo_bpm_median=tempo)


def _grid(count: int, step: float = 0.5, bpb: int = 4) -> BeatGrid:
    """Return a grid of ``count`` evenly spaced beats (0.5 s is 120 BPM)."""
    return _grid_from_times([k * step for k in range(count)], bpb)


def _note(midi: int, start: float, amplitude: float = 0.5) -> RawNote:
    return RawNote(start=start, end=start + 0.2, midi=midi, amplitude=amplitude)


def _group(t: float, *notes: RawNote, chord: str | None = None) -> NoteGroup:
    ordered = tuple(sorted(notes, key=lambda note: note.midi))
    return NoteGroup(t=t, notes=ordered, chord_name=chord)


def _single(t: float, midi: int, amplitude: float = 0.5) -> NoteGroup:
    return _group(t, _note(midi, t, amplitude))


def _layout(measure: QMeasure) -> list[tuple[int, int, bool]]:
    """Return (pos16, dur16, has_notes) for every event of the measure."""
    return [(event.pos16, event.dur16, bool(event.notes)) for event in measure.events]


def _onsets(measure: QMeasure) -> list[tuple[int, int]]:
    """Return (pos16, dur16) for every event that carries notes."""
    return [(event.pos16, event.dur16) for event in measure.events if event.notes]


def _leading_rests(measure: QMeasure) -> list[int]:
    """Return the durations of the rests before the first note of the measure."""
    durations: list[int] = []
    for event in measure.events:
        if event.notes:
            break
        durations.append(event.dur16)
    return durations


def _assert_well_formed(measures: list[QMeasure], bpb: int) -> None:
    """Check indexes, contiguity, allowed durations, rest chords and the bar length."""
    bar16 = bpb * 4
    for index, measure in enumerate(measures):
        assert measure.index == index
        assert measure.start_beat == index * bpb
        cursor = 0
        for event in measure.events:
            assert event.pos16 == cursor
            assert event.dur16 in ALLOWED_DUR16
            if not event.notes:
                assert event.chord_name is None
            midis = [note.midi for note in event.notes]
            assert midis == sorted(midis)
            cursor += event.dur16
        assert cursor == bar16


def test_known_positions_at_120_bpm() -> None:
    measures = quantize(
        [_single(0.0, 40), _single(0.125, 41), _single(0.5, 42), _single(1.0, 43)],
        _grid(16),
    )

    assert len(measures) == 4
    assert _onsets(measures[0]) == [(0, 1), (1, 3), (4, 4), (8, 8)]
    midis = [event.notes[0].midi for event in measures[0].events if event.notes]
    assert midis == [40, 41, 42, 43]


def test_positions_round_half_up() -> None:
    measures = quantize([_single(0.13, 40)], _grid(16))
    assert _onsets(measures[0]) == [(1, 12)]

    measures = quantize([_single(0.0625, 40), _single(0.1875, 41)], _grid(16))
    assert _onsets(measures[0]) == [(1, 1), (2, 12)]


def test_tempo_ramp_places_off_beat_eighths_on_sixteenth_grid() -> None:
    count = 32
    times = [0.0]
    for k in range(count - 1):
        bpm = 100.0 + 30.0 * k / (count - 1)
        times.append(times[-1] + 60.0 / bpm)
    grid = _grid_from_times(times, 4)
    groups = [_single(times[k] + 0.5 * (times[k + 1] - times[k]), 40 + k) for k in range(8)]

    measures = quantize(groups, grid)

    assert _onsets(measures[0]) == [(2, 4), (6, 4), (10, 4), (14, 2)]
    assert _onsets(measures[1]) == [(2, 4), (6, 4), (10, 4), (14, 2)]
    _assert_well_formed(measures, 4)


def test_every_measure_sums_to_bar_length_in_4_4_and_3_4() -> None:
    groups = [_single(t, 40) for t in (0.0, 0.25, 0.75, 1.1, 2.6, 3.3, 5.0, 6.2)]

    _assert_well_formed(quantize(groups, _grid(16)), 4)
    _assert_well_formed(quantize(groups, _grid(12, bpb=3)), 3)


@pytest.mark.parametrize(
    ("onset_t", "leading"),
    [(0.625, [4, 1]), (0.875, [6, 1]), (1.25, [8, 2])],
)
def test_gap_before_first_onset_is_filled_greedily(onset_t: float, leading: list[int]) -> None:
    measures = quantize([_single(onset_t, 40)], _grid(16))

    assert _leading_rests(measures[0]) == leading
    _assert_well_formed(measures, 4)


def test_empty_bar_is_a_single_rest() -> None:
    measures = quantize([_single(2.0, 40)], _grid(8))

    assert _layout(measures[0]) == [(0, 16, False)]
    assert _layout(measures[1]) == [(0, 16, True)]


def test_empty_three_four_bar_is_a_single_rest_of_twelve() -> None:
    measures = quantize([_single(1.5, 40)], _grid(12, bpb=3))

    assert _layout(measures[0]) == [(0, 12, False)]
    assert _layout(measures[1]) == [(0, 12, True)]
    _assert_well_formed(measures, 3)


def test_note_does_not_cross_barline() -> None:
    measures = quantize([_single(1.75, 40), _single(2.125, 41)], _grid(16))

    assert _onsets(measures[0]) == [(14, 2)]
    assert _layout(measures[0])[-1] == (14, 2, True)
    assert _onsets(measures[1]) == [(1, 12)]


def test_duration_is_largest_allowed_value_that_fits() -> None:
    measures = quantize([_single(0.0, 40), _single(1.875, 41)], _grid(16))

    assert _layout(measures[0]) == [(0, 12, True), (12, 3, False), (15, 1, True)]


def test_groups_on_same_sixteenth_merge_and_keep_higher_confidence() -> None:
    groups = [_single(0.0, 40, 0.2), _single(0.01, 40, 0.9), _single(0.01, 45, 0.6)]

    measures = quantize(groups, _grid(16))

    assert measures[0].events[0].notes == (
        QNote(midi=40, t_onset=0.01, confidence=0.9),
        QNote(midi=45, t_onset=0.01, confidence=0.6),
    )


def test_merged_event_keeps_six_strongest_notes_sorted_by_midi() -> None:
    amplitudes = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
    first = _group(0.0, *[_note(40 + i, 0.0, amplitudes[i]) for i in range(4)])
    second = _group(0.01, *[_note(44 + i, 0.01, amplitudes[4 + i]) for i in range(4)])

    measures = quantize([first, second], _grid(16))

    assert [note.midi for note in measures[0].events[0].notes] == [42, 43, 44, 45, 46, 47]


def test_chord_name_is_kept_when_merged_notes_match_the_named_group() -> None:
    group = _group(0.0, _note(40, 0.0), _note(47, 0.0), _note(52, 0.0), chord="E5")

    measures = quantize([group], _grid(16))

    assert measures[0].events[0].chord_name == "E5"


def test_chord_name_is_dropped_when_merge_adds_notes() -> None:
    named = _group(0.0, _note(40, 0.0), _note(47, 0.0), _note(52, 0.0), chord="E5")

    measures = quantize([named, _single(0.01, 45)], _grid(16))

    assert measures[0].events[0].chord_name is None


def test_groups_outside_the_grid_are_dropped() -> None:
    groups = [_single(-0.1, 40), _single(7.9, 41), _single(8.0, 42)]

    measures = quantize(groups, _grid(16))

    assert _onsets(measures[3]) == [(15, 1)]
    assert all(not event.notes for measure in measures[:3] for event in measure.events)


def test_qnote_takes_onset_and_amplitude_from_raw_note() -> None:
    measures = quantize([_group(0.0, _note(40, 0.02, 0.7))], _grid(16))

    assert measures[0].events[0].notes == (QNote(midi=40, t_onset=0.02, confidence=0.7),)


def test_empty_input_gives_all_rest_measures() -> None:
    measures = quantize([], _grid(16))

    assert len(measures) == 4
    assert all(_layout(measure) == [(0, 16, False)] for measure in measures)
    _assert_well_formed(measures, 4)


def test_grid_shorter_than_one_bar_gives_no_measures() -> None:
    assert quantize([_single(0.0, 40)], _grid(3)) == []


def test_output_is_deterministic_and_independent_of_input_order() -> None:
    groups = [_single(0.0, 40), _single(0.75, 45), _single(1.1, 47)]
    grid = _grid(16)

    first = quantize(groups, grid)

    assert quantize(groups, grid) == first
    assert quantize(list(reversed(groups)), grid) == first


def test_extrapolation_past_the_last_beat_uses_the_last_interval() -> None:
    times = [0.5 * k for k in range(15)]
    times.append(times[-1] + 0.2)
    grid = _grid_from_times(times, 4)
    # Half of the short last interval after the final beat: q = 15.5, sixteenth 62.
    t = times[-1] + 0.1

    measures = quantize([_single(t, 40)], grid)

    assert _onsets(measures[3]) == [(14, 2)]


def test_groups_without_notes_are_ignored() -> None:
    empty = NoteGroup(t=1.0, notes=(), chord_name=None)

    measures = quantize([_single(0.0, 40), empty, _single(3.0, 45)], _grid(8))

    assert [(e.pos16, e.dur16) for e in measures[0].events] == [(0, 16)]
    assert [(e.pos16, e.dur16) for e in measures[1].events if e.notes] == [(8, 8)]


def test_same_pitch_ties_prefer_higher_confidence_then_earlier_onset() -> None:
    late = _group(0.0, _note(40, 0.02, 0.5))
    early = _group(0.01, _note(40, 0.0, 0.5))

    (event,) = [e for e in quantize([late, early], _grid(8))[0].events if e.notes]

    assert event.notes == (QNote(midi=40, t_onset=0.0, confidence=0.5),)


def test_cap_of_six_keeps_lowest_midi_among_equal_confidence() -> None:
    group = _group(0.0, *[_note(40 + k, 0.0, 0.5) for k in range(7)])

    (event,) = [e for e in quantize([group], _grid(8))[0].events if e.notes]

    assert [note.midi for note in event.notes] == [40, 41, 42, 43, 44, 45]


def test_louder_named_group_decides_the_chord_name() -> None:
    quiet = _group(0.0, _note(40, 0.0, 0.2), _note(47, 0.0, 0.2), chord="A5")
    loud = _group(0.01, _note(40, 0.01, 0.9), _note(47, 0.01, 0.9), chord="E5")

    (event,) = [e for e in quantize([quiet, loud], _grid(8))[0].events if e.notes]

    assert event.chord_name == "E5"


def test_separate_onsets_on_one_sixteenth_are_not_merged_into_a_chord() -> None:
    # At 90 BPM a sixteenth lasts 167 ms: onsets 120 ms apart round to the same sixteenth.
    grid = _grid(16, step=60.0 / 90.0)
    groups = [_single(0.0, 40), _single(0.12, 43)]

    measures = quantize(groups, grid)

    events = [event for event in measures[0].events if event.notes]
    assert [[note.midi for note in event.notes] for event in events] == [[40], [43]]
    assert [event.pos16 for event in events] == [0, 1]


def test_onsets_closer_than_the_separation_limit_still_merge() -> None:
    measures = quantize([_single(0.0, 40), _single(0.05, 43)], _grid(16, step=60.0 / 90.0))

    events = [event for event in measures[0].events if event.notes]
    assert len(events) == 1
    assert [note.midi for note in events[0].notes] == [40, 43]


def test_separate_onsets_shift_at_most_one_sixteenth_from_their_natural_position() -> None:
    step = 60.0 / 60.0  # 250 ms sixteenths
    groups = [_single(0.0, 40), _single(0.1, 41), _single(0.2, 42)]

    measures = quantize(groups, _grid(16, step=step))

    positions = [event.pos16 for event in measures[0].events if event.notes]
    assert positions == [0, 1, 2]  # natural positions are 0, 0 and 1
