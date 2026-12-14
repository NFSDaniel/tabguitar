"""Tests for tabstudio.fretboard: candidate frets, power chords, Viterbi choice and validity."""

from __future__ import annotations

import itertools
import random

import pytest
from tabstudio.fretboard import FretCost, assign_positions, candidates
from tabstudio.quantize import QEvent, QMeasure, QNote
from tabstudio.song_model import (
    TUNINGS,
    Audio,
    Beat,
    BeatMap,
    Measure,
    Song,
    SongMeta,
    Tuning,
    validate,
)

STANDARD = Tuning(name="standard", midi=TUNINGS["standard"])
DROPD = Tuning(name="dropd", midi=TUNINGS["dropd"])
EB = Tuning(name="eb", midi=TUNINGS["eb"])


def _q(midi: int, confidence: float = 0.5, t: float = 0.0) -> QNote:
    return QNote(midi=midi, t_onset=t, confidence=confidence)


def _event(pos: int, dur: int, *notes: QNote, chord: str | None = None) -> QEvent:
    return QEvent(pos16=pos, dur16=dur, chord_name=chord, notes=tuple(notes))


def _rest(pos: int, dur: int) -> QEvent:
    return QEvent(pos16=pos, dur16=dur, chord_name=None, notes=())


def _measure(index: int, *events: QEvent) -> QMeasure:
    return QMeasure(index=index, start_beat=index * 4, events=tuple(events))


def _placed(measure: Measure) -> list[tuple[int, int]]:
    """Return (string, fret) of every note of the measure in event order."""
    return [(note.string, note.fret) for event in measure.events for note in event.notes]


def _single_note_measure(midis: list[int], tuning: Tuning) -> list[tuple[int, int]]:
    measure = _measure(0, *[_event(i, 1, _q(midi)) for i, midi in enumerate(midis)])
    (result,) = assign_positions([measure], tuning)
    return _placed(result)


def _song(tuning: Tuning, measures: list[Measure]) -> Song:
    beats = tuple(
        Beat(t=k * 0.5, downbeat=k % 4 == 0, extrapolated=False) for k in range(4 * len(measures))
    )
    return Song(
        format_version=1,
        pipeline_version="test",
        song_id="test-song",
        meta=SongMeta(
            title="Test",
            artist="Test",
            duration_sec=beats[-1].t + 1.0,
            source_filename="test.wav",
            created_at="2026-01-01T00:00:00Z",
        ),
        tuning=tuning,
        audio=Audio(sample_rate=44100, stems=()),
        time_signature=(4, 4),
        beat_map=BeatMap(tempo_bpm_median=120.0, beats=beats),
        measures=tuple(measures),
    )


def test_candidates_for_e4_in_standard_tuning() -> None:
    assert candidates(64, STANDARD) == [(1, 0), (2, 5), (3, 9), (4, 14), (5, 19)]


def test_candidates_include_high_frets_when_max_fret_allows() -> None:
    assert (6, 24) in candidates(64, STANDARD, max_fret=24)


def test_candidates_use_the_dropped_d_tuning() -> None:
    assert candidates(38, DROPD) == [(6, 0)]


def test_candidates_out_of_range_is_empty() -> None:
    assert candidates(30, STANDARD) == []
    assert candidates(100, STANDARD) == []


def test_e_minor_pentatonic_box_resolves_to_the_standard_fingering() -> None:
    midis = [40, 43, 45, 47, 50, 52, 55, 57, 59, 62, 64]

    assert _single_note_measure(midis, STANDARD) == [
        (6, 0),
        (6, 3),
        (5, 0),
        (5, 2),
        (4, 0),
        (4, 2),
        (3, 0),
        (3, 2),
        (2, 0),
        (2, 3),
        (1, 0),
    ]


def test_e5_power_chord_is_0_2_2_on_strings_6_5_4() -> None:
    measure = _measure(0, _event(0, 16, _q(40), _q(47), _q(52), chord="E5"))

    (result,) = assign_positions([measure], STANDARD)

    assert _placed(result) == [(4, 2), (5, 2), (6, 0)]
    assert result.events[0].chord_name == "E5"


def test_a5_power_chord_is_0_2_2_on_strings_5_4_3() -> None:
    measure = _measure(0, _event(0, 16, _q(45), _q(52), _q(57), chord="A5"))

    (result,) = assign_positions([measure], STANDARD)

    assert _placed(result) == [(3, 2), (4, 2), (5, 0)]


def test_g5_power_chord_at_a_higher_root_is_3_5_5_on_strings_6_5_4() -> None:
    measure = _measure(0, _event(0, 16, _q(43), _q(50), _q(55)))

    (result,) = assign_positions([measure], STANDARD)

    assert _placed(result) == [(4, 5), (5, 5), (6, 3)]


def test_two_note_power_chord_uses_root_and_fifth() -> None:
    measure = _measure(0, _event(0, 16, _q(40), _q(47)))

    (result,) = assign_positions([measure], STANDARD)

    assert _placed(result) == [(5, 2), (6, 0)]


def test_power_chord_in_dropped_d_tuning_is_open_strings() -> None:
    measure = _measure(0, _event(0, 16, _q(38), _q(45), _q(50)))

    (result,) = assign_positions([measure], DROPD)

    assert _placed(result) == [(4, 0), (5, 0), (6, 0)]


def test_power_chord_in_eb_tuning_is_0_2_2_on_strings_6_5_4() -> None:
    measure = _measure(0, _event(0, 16, _q(39), _q(46), _q(51)))

    (result,) = assign_positions([measure], EB)

    assert _placed(result) == [(4, 2), (5, 2), (6, 0)]


@pytest.mark.parametrize("tuning", [STANDARD, DROPD, EB], ids=["standard", "dropd", "eb"])
def test_repeated_riff_gives_identical_assignments_and_small_hand_moves(tuning: Tuning) -> None:
    motif = [52, 55, 57, 59]
    measures = [
        _measure(k, *[_event(i * 4, 4, _q(midi)) for i, midi in enumerate(motif)]) for k in range(8)
    ]

    results = assign_positions(measures, tuning)

    repetitions = [_placed(measure) for measure in results]
    assert all(rep == repetitions[0] for rep in repetitions[1:])
    hands = [
        min(fret for fret in (note.fret for note in event.notes) if fret > 0)
        for measure in results
        for event in measure.events
        if any(note.fret > 0 for note in event.notes)
    ]
    assert max(abs(b - a) for a, b in itertools.pairwise(hands)) <= 4


def test_a_repeated_riff_keeps_its_strings_and_position_instead_of_drifting() -> None:
    riff = [52, 55, 57, 59]
    measures = [
        _measure(k, *[_event(i * 4, 4, _q(midi)) for i, midi in enumerate(riff)]) for k in range(6)
    ]

    results = assign_positions(measures, STANDARD)

    per_bar = [
        {note.midi: (note.string, note.fret) for event in m.events for note in event.notes}
        for m in results
    ]
    assert all(bar == per_bar[0] for bar in per_bar[1:])
    assert (
        max(fret for _, fret in per_bar[0].values()) - min(fret for _, fret in per_bar[0].values())
        <= 4
    )


def test_open_position_pentatonic_phrase_does_not_jump_up_the_neck() -> None:
    phrase = [40, 43, 45, 47, 50, 52, 55]
    measures = [
        _measure(k, *[_event(i * 4, 4, _q(midi)) for i, midi in enumerate(chunk)])
        for k, chunk in enumerate((phrase[:4], phrase[4:]))
    ]

    results = assign_positions(measures, STANDARD)

    frets = [note.fret for measure in results for event in measure.events for note in event.notes]
    assert max(frets) <= 5


def test_e5_and_a5_stay_0_2_2_next_to_each_other() -> None:
    measure = _measure(
        0,
        _event(0, 8, _q(40), _q(47), _q(52), chord="E5"),
        _event(8, 8, _q(45), _q(52), _q(57), chord="A5"),
    )

    (result,) = assign_positions([measure], STANDARD)

    assert _placed(result) == [(4, 2), (5, 2), (6, 0), (3, 2), (4, 2), (5, 0)]


class _Bass:
    """Stand-in for ``BassTrack``: the pitch class and share of one onset time."""

    def __init__(self, pitch_class: int) -> None:
        self.pitch_class = pitch_class

    def dominant_pitch_class(self, t: float) -> tuple[int, float] | None:
        return self.pitch_class, 0.6


def test_a_bass_root_anchors_the_lowest_note_on_a_low_string() -> None:
    measure = _measure(0, _event(0, 16, _q(57), _q(60)))
    cost = FretCost(height_weight=0.0)

    (unanchored,) = assign_positions([measure], STANDARD, cost)
    (anchored,) = assign_positions([measure], STANDARD, cost, bass=_Bass(9))
    (ignored,) = assign_positions(
        [measure], STANDARD, FretCost(bass_root_weight=0.0, height_weight=0.0), _Bass(9)
    )

    assert _placed(unanchored) == [(2, 1), (3, 2)]
    assert _placed(anchored) == [(3, 5), (4, 7)]
    assert _placed(ignored) == _placed(unanchored)


def test_a_bass_root_is_a_cost_and_never_drops_a_note() -> None:
    measure = _measure(0, _event(0, 16, _q(52), _q(59)))

    (result,) = assign_positions([measure], STANDARD, bass=_Bass(2))

    assert sorted(note.midi for note in result.events[0].notes) == [52, 59]


def test_a_silent_bass_leaves_the_fingering_alone() -> None:
    class Silent:
        def dominant_pitch_class(self, t: float) -> None:
            return None

    measure = _measure(0, _event(0, 16, _q(57), _q(64)))

    (quiet,) = assign_positions([measure], STANDARD, bass=Silent())
    (plain,) = assign_positions([measure], STANDARD)

    assert quiet == plain


def test_the_search_is_deterministic_and_does_not_mutate_its_input() -> None:
    rng = random.Random(42)
    measures = [
        _measure(
            k,
            *[
                _event(pos, 4, *[_q(rng.randint(40, 70), rng.random()) for _ in range(pos % 3)])
                for pos in range(0, 16, 4)
            ],
        )
        for k in range(6)
    ]
    snapshot = [
        (
            measure.index,
            measure.start_beat,
            tuple((e.pos16, e.dur16, e.chord_name, e.notes) for e in measure.events),
        )
        for measure in measures
    ]

    first = assign_positions(measures, STANDARD)
    second = assign_positions(measures, STANDARD)

    assert first == second
    assert [
        (
            measure.index,
            measure.start_beat,
            tuple((e.pos16, e.dur16, e.chord_name, e.notes) for e in measure.events),
        )
        for measure in measures
    ] == snapshot


def test_impossible_chord_drops_the_weaker_of_two_notes_on_one_string() -> None:
    measure = _measure(0, _event(0, 16, _q(40, 0.9), _q(41, 0.3)))

    (result,) = assign_positions([measure], STANDARD)

    assert [(n.midi, n.string, n.fret) for n in result.events[0].notes] == [(40, 6, 0)]


def test_impossible_span_drops_the_weakest_note() -> None:
    measure = _measure(0, _event(0, 16, _q(52, 0.5), _q(63, 0.9)))

    (result,) = assign_positions([measure], STANDARD, FretCost(max_span=0))

    assert [note.midi for note in result.events[0].notes] == [63]


def test_all_unplayable_event_becomes_a_rest() -> None:
    measure = _measure(0, _event(0, 8, _q(30), _q(31), chord="X"), _event(8, 8, _q(40)))

    (result,) = assign_positions([measure], STANDARD)

    dropped = result.events[0]
    assert dropped.notes == ()
    assert dropped.chord_name is None
    assert _placed(result) == [(6, 0)]


def test_rests_pass_through_unchanged() -> None:
    measure = _measure(0, _rest(0, 4), _event(4, 4, _q(40)), _rest(8, 8))

    (result,) = assign_positions([measure], STANDARD)

    assert [(e.pos16, e.dur16, e.chord_name, e.notes) for e in result.events[::2]] == [
        (0, 4, None, ()),
        (8, 8, None, ()),
    ]
    assert result.index == 0
    assert result.start_beat == 0


def test_empty_input_gives_empty_output() -> None:
    assert assign_positions([], STANDARD) == []


def test_random_mix_of_events_validates() -> None:
    rng = random.Random(1234)
    measures: list[QMeasure] = []
    for k in range(50):
        events = []
        for pos in range(0, 16, 4):
            count = rng.randint(0, 3)
            notes = [_q(rng.randint(40, 76), rng.random()) for _ in range(count)]
            events.append(_event(pos, 4, *notes))
        measures.append(_measure(k, *events))

    results = assign_positions(measures, STANDARD)

    assert len(results) == 50
    assert validate(_song(STANDARD, results)) == []


def test_song_built_from_output_validates() -> None:
    measures = [
        _measure(0, _event(0, 8, _q(40)), _event(8, 8, _q(47), _q(52), chord="E5")),
        _measure(1, _rest(0, 16)),
    ]

    results = assign_positions(measures, STANDARD)

    assert validate(_song(STANDARD, results)) == []


def test_output_is_deterministic() -> None:
    rng = random.Random(99)
    measures = [
        _measure(
            k, *[_event(pos, 4, _q(rng.randint(40, 70), rng.random())) for pos in range(0, 16, 4)]
        )
        for k in range(10)
    ]

    assert assign_positions(measures, STANDARD) == assign_positions(measures, STANDARD)


def _run(
    events: list[list[int | tuple[int, float]]],
    cost: FretCost | None = None,
    tuning: Tuning = STANDARD,
) -> list[list[tuple[int, int, int]]]:
    """Assign one measure of events (each a list of MIDI pitches or (MIDI, confidence) pairs).

    Returns (midi, string, fret) per note of each event, notes ordered by string.
    """
    qevents = []
    for pos, notes in enumerate(events):
        qnotes = tuple(
            _q(item) if isinstance(item, int) else _q(item[0], item[1]) for item in notes
        )
        qevents.append(_event(pos, 1, *qnotes))
    weights = FretCost() if cost is None else cost
    (result,) = assign_positions([_measure(0, *qevents)], tuning, weights)
    return [[(note.midi, note.string, note.fret) for note in e.notes] for e in result.events]


def test_viterbi_accepts_a_costlier_first_voicing_to_avoid_a_hand_jump() -> None:
    assert _run([[55, 58], [44]]) == [[(58, 3, 3), (55, 4, 5)], [(44, 6, 4)]]


def test_greedy_first_choice_is_kept_when_states_or_hand_moves_are_limited() -> None:
    greedy = [[(55, 3, 0), (58, 4, 8)], [(44, 6, 4)]]
    base_cost = FretCost(height_weight=0.0)

    assert _run([[55, 58], [44]], FretCost(max_states=1, height_weight=0.0)) == greedy
    assert (
        _run(
            [[55, 58], [44]],
            FretCost(hand_move_weight=0.0, hand_position_weight=0.0, height_weight=0.0),
        )
        == greedy
    )
    assert _run([[55, 58], [44]], base_cost) != greedy


def test_truncated_candidate_set_picks_a_voicing_the_full_search_avoids() -> None:
    sequence = [[51], [64, 65], [48]]
    base_cost = FretCost(height_weight=0.0)

    assert _run(sequence, base_cost) == [[(51, 5, 6)], [(64, 1, 0), (65, 2, 6)], [(48, 6, 8)]]
    assert _run(sequence, FretCost(max_states=1, height_weight=0.0)) == [
        [(51, 4, 1)],
        [(64, 1, 0), (65, 2, 6)],
        [(48, 5, 3)],
    ]


def test_open_only_event_does_not_reset_the_hand_position() -> None:
    base = _run([[55, 58], [44]])

    with_open = _run([[55, 58], [40], [44]])

    assert with_open[0] == base[0]
    assert with_open[1] == [(40, 6, 0)]
    assert with_open[2] == base[1]


def test_chord_with_an_open_string_keeps_its_fretted_hand_position() -> None:
    assert _run([[40, 52], [44]])[1] == _run([[52], [44]])[1]
    assert _run([[40, 52], [44]])[0] == [(52, 4, 2), (40, 6, 0)]


def test_open_string_bonus_decides_between_open_and_fretted_voicing() -> None:
    assert _run([[45]]) == [[(45, 5, 0)]]
    assert _run([[45]], FretCost(open_bonus=-10.0)) == [[(45, 6, 5)]]


def test_five_fret_shift_inside_the_window_keeps_the_hand_and_a_jump_is_charged() -> None:
    # 52 (E3) sets the hand at fret 2; 57 (A3) on 3-2 stays inside it, 4-7 reaches out.
    assert _run([[52], [57]]) == [[(52, 4, 2)], [(57, 3, 2)]]


def test_a_phrase_in_one_position_does_not_drift_towards_the_open_strings() -> None:
    # C#5 and G#4 have several positions; both stay where the phrase started.
    assert _run([[61], [68], [61]], FretCost(height_weight=0.0)) == [
        [(61, 2, 2)],
        [(68, 1, 4)],
        [(61, 2, 2)],
    ]


def test_string_weight_decides_between_repeating_and_crossing_a_string() -> None:
    repeat = [[57], [60]]
    crossing = FretCost(string_weight=0.0, height_weight=0.0)

    assert _run(repeat, FretCost(height_weight=0.0)) == [[(57, 3, 2)], [(60, 3, 5)]]
    assert _run(repeat, crossing)[1] == [(60, 2, 1)]


def test_span_weight_decides_between_two_fretted_chord_voicings() -> None:
    assert _run([[44, 56]], FretCost(span_weight=100.0)) == [[(56, 4, 6), (44, 6, 4)]]


def test_chord_with_span_four_is_kept_and_span_three_drops_the_weaker_note() -> None:
    assert _run([[(46, 0.9), (47, 0.5)]]) == [[(47, 5, 2), (46, 6, 6)]]
    assert _run([[(46, 0.9), (47, 0.5)]], FretCost(max_span=3)) == [[(46, 5, 1)]]


def test_chord_needing_a_span_beyond_four_drops_the_unreachable_note() -> None:
    chord = [[(56, 0.9), (85, 0.5)]]

    assert _run(chord) == [[(56, 3, 1)]]
    assert len(_run(chord, FretCost(max_span=10))[0]) == 2


def test_open_strings_do_not_count_toward_the_span() -> None:
    assert _run([[40, 52]], FretCost(max_span=0)) == [[(52, 4, 2), (40, 6, 0)]]


def test_fret_22_is_playable_and_fret_23_is_not() -> None:
    assert (6, 22) in candidates(62, STANDARD)
    assert (6, 23) not in candidates(63, STANDARD)
    assert candidates(87, STANDARD) == []
    assert _run([[86]]) == [[(86, 1, 22)]]
    assert _run([[87]]) == [[]]


def test_six_note_chord_is_kept_whole() -> None:
    chord = [40, 47, 52, 56, 59, 64]

    assert _run([chord]) == [
        [(64, 1, 0), (59, 2, 0), (56, 3, 1), (52, 4, 2), (47, 5, 2), (40, 6, 0)]
    ]


def test_seven_note_chord_loses_only_its_weakest_note() -> None:
    chord = [(40, 0.5), (47, 0.5), (52, 0.5), (56, 0.5), (59, 0.5), (64, 0.5), (71, 0.1)]

    assert _run([chord]) == [
        [(64, 1, 0), (59, 2, 0), (56, 3, 1), (52, 4, 2), (47, 5, 2), (40, 6, 0)]
    ]


def test_power_chord_from_two_notes_uses_root_and_fifth() -> None:
    assert _run([[43, 50]]) == [[(50, 5, 5), (43, 6, 3)]]


def test_power_chord_on_strings_4_3_2_when_the_root_is_high() -> None:
    assert _run([[50, 57, 62]]) == [[(62, 2, 3), (57, 3, 2), (50, 4, 0)]]


def test_power_chord_with_frets_above_22_is_not_used() -> None:
    (event,) = _run([[71, 78]])

    assert [fret for _, _, fret in event] == [14, 12]
    assert all(fret <= 22 for _, _, fret in event)


def test_equal_confidence_drops_the_higher_midi_note() -> None:
    assert _run([[(40, 0.5), (41, 0.5)]]) == [[(40, 6, 0)]]


def test_unplayable_note_is_dropped_before_confidence_is_compared() -> None:
    assert _run([[(30, 0.9), (52, 0.2), (59, 0.1)]]) == [[(59, 3, 4), (52, 4, 2)]]


def test_kept_notes_keep_their_onset_and_confidence() -> None:
    measure = _measure(0, _event(0, 16, QNote(midi=52, t_onset=0.123, confidence=0.77)))

    (result,) = assign_positions([measure], STANDARD)

    (note,) = result.events[0].notes
    assert (note.t_onset, note.confidence) == (0.123, 0.77)
