"""Assign guitar string and fret positions to quantized events.

``candidates`` lists the frets that sound a MIDI pitch. ``assign_positions`` picks one
playable voicing per event with a Viterbi search over the sounding events of a song,
offering power-chord shapes as extra voicings. The cost model follows how a guitarist
plays: a phrase keeps its strings, one hand position covers the events whose frets fit
inside it, and a bass root anchors the lowest note on a low string. Notes that cannot be
played are dropped instead of raising. The functions are pure and deterministic and do no
I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from tabstudio.quantize import QEvent, QMeasure, QNote
from tabstudio.song_model import Event, Measure, Note, Tuning

__all__ = ["BassRoots", "FretCost", "assign_positions", "candidates"]

DEFAULT_MAX_FRET = 22
_MAX_NOTES_PER_EVENT = 6
_BEAM_WIDTH = 200
_POWER_ROOT_STRINGS = (6, 5, 4)
_BASS_MIN_SHARE = 0.2
# A finger can fret one fret below the lowest note of the previous voicing, so the hand
# window starts there and is ``max_span`` frets wide.
_HAND_BELOW = 1

# One placed note of a voicing: (index into the event's notes, string, fret).
_Pick = tuple[int, int, int]
# A DP state: the fret window start of the last fretted voicing and its anchor string.
_State = tuple[int | None, int]


class BassRoots(Protocol):
    """Pitch-class evidence of a bass stem, as ``tabstudio.bass_track.BassTrack`` provides.

    ``assign_positions`` only needs ``dominant_pitch_class``, so the fretboard stays free of
    audio code and any object with that method can anchor the roots of a song.
    """

    def dominant_pitch_class(self, t: float) -> tuple[int, float] | None:
        """Return the strongest pitch class around ``t`` and its share, or None."""


@dataclass(frozen=True)
class FretCost:
    """Weights of the fingering cost model and the limits of the state search.

    Lower cost is better. The model describes what a guitarist's left hand does, not how low
    a fret is:

    - ``string_weight`` for changing the anchor string (the string of the lowest note of the
      voicing). Repeating the string of the previous sounding event is free, so a phrase and
      a repeated riff keep their fingering instead of drifting across the neck.
    - ``hand_position_weight`` per fret a voicing reaches outside the current hand position.
      The hand position is a ``max_span``-fret window: an event whose frets fall inside it is
      free, one that forces a jump pays for the distance. Nothing is measured against an
      absolute fret, so the prior never drags the tab towards the open position.
    - ``hand_move_weight`` per fret the hand position travels to cover a voicing that does not
      fit inside the current window, charged once for the window slide and once for the travel.
    - ``span_weight`` per fret of the voicing's own span and ``open_bonus`` per open string.
    - ``power_chord_bonus`` for a root-fifth(-octave) shape.
    - ``bass_root_weight`` charged when the lowest note of the event is not the bass root on
      a low string (``6``, ``5`` or ``4``). It is a cost and never a constraint, so a shape
      that disagrees with the bass is still playable.
    - ``height_weight`` per fret of the voicing's lowest fretted note (the hand position).
      This absolute-position term keeps the tab near the nut when phrases are equally cheap
      elsewhere; it is a tunable knob, not a hard constraint.
    """

    string_weight: float = 1.0
    hand_position_weight: float = 2.0
    hand_move_weight: float = 1.0
    span_weight: float = 1.0
    open_bonus: float = 0.5
    power_chord_bonus: float = 20.0
    bass_root_weight: float = 2.0
    height_weight: float = 1.0
    max_states: int = 50
    max_span: int = 4


@dataclass(frozen=True)
class _Option:
    """A voicing of one event: placed notes sorted by string, cost, fret window and string."""

    assignment: tuple[_Pick, ...]
    cost: float
    hand: int | None
    top: int | None
    string: int


@dataclass(frozen=True)
class _Slot:
    """An event that keeps at least one playable voicing, with its position in the input."""

    measure_index: int
    event_index: int
    notes: tuple[QNote, ...]
    options: tuple[_Option, ...]


def candidates(
    midi: int, tuning: Tuning, max_fret: int = DEFAULT_MAX_FRET
) -> list[tuple[int, int]]:
    """Return every ``(string, fret)`` that sounds ``midi``, sorted by fret, then string."""
    found = [
        (string, midi - open_midi)
        for string, open_midi in enumerate(tuning.midi, start=1)
        if 0 <= midi - open_midi <= max_fret
    ]
    return sorted(found, key=lambda pair: (pair[1], pair[0]))


def assign_positions(
    qmeasures: Sequence[QMeasure],
    tuning: Tuning,
    cost: FretCost = FretCost(),
    bass: BassRoots | None = None,
) -> list[Measure]:
    """Choose a string and fret for every note of the quantized measures.

    ``bass`` optionally supplies the pitch class the bass stem plays at each event onset; the
    lowest note of the event is then cheapest as that root on a low string, so a riff keeps
    its root where the band plays it. Without ``bass`` (or where the bass is silent) the
    fingering follows the notes alone.

    Events that cannot be played in full lose their weakest notes until they can; events
    with no playable note left become rests. Rests and measure fields pass through unchanged.
    """
    slots: list[_Slot] = []
    for m_index, measure in enumerate(qmeasures):
        for e_index, event in enumerate(measure.events):
            if not event.notes:
                continue
            notes, options = _resolve(event, tuning, cost, _bass_root(event, bass))
            if options:
                slots.append(_Slot(m_index, e_index, notes, tuple(options)))

    chosen = _viterbi([slot.options for slot in slots], cost)
    placed: dict[tuple[int, int], tuple[Note, ...]] = {}
    for slot, pick in zip(slots, chosen, strict=True):
        option = slot.options[pick]
        placed[(slot.measure_index, slot.event_index)] = tuple(
            Note(
                string=string,
                fret=fret,
                midi=slot.notes[index].midi,
                t_onset=slot.notes[index].t_onset,
                confidence=slot.notes[index].confidence,
                palm_mute=False,
            )
            for index, string, fret in option.assignment
        )

    return [
        Measure(
            index=measure.index,
            start_beat=measure.start_beat,
            events=tuple(
                _output_event(event, placed.get((m_index, e_index), ()))
                for e_index, event in enumerate(measure.events)
            ),
        )
        for m_index, measure in enumerate(qmeasures)
    ]


def _bass_root(event: QEvent, bass: BassRoots | None) -> int | None:
    """Return the pitch class the bass plays at the onset of ``event``, or None."""
    if bass is None:
        return None
    found = bass.dominant_pitch_class(min(note.t_onset for note in event.notes))
    if found is None or found[1] < _BASS_MIN_SHARE:
        return None
    return int(found[0])


def _output_event(event: QEvent, notes: tuple[Note, ...]) -> Event:
    """Build the output event; an event without placed notes is a rest."""
    return Event(
        pos16=event.pos16,
        dur16=event.dur16,
        chord_name=event.chord_name if notes else None,
        notes=notes,
    )


def _resolve(
    event: QEvent, tuning: Tuning, cost: FretCost, root: int | None
) -> tuple[tuple[QNote, ...], tuple[_Option, ...]]:
    """Drop unplayable notes until the event has a voicing; return kept notes and voicings."""
    notes = sorted(event.notes, key=lambda note: (note.midi, note.t_onset))
    notes = [note for note in notes if candidates(note.midi, tuning)]
    while len(notes) > _MAX_NOTES_PER_EVENT:
        notes.pop(_weakest(notes))
    while notes:
        options = _options(notes, tuning, cost, root)
        if options:
            return tuple(notes), tuple(options)
        notes.pop(_weakest(notes))
    return (), ()


def _weakest(notes: Sequence[QNote]) -> int:
    """Index of the note to drop: lowest confidence, then the larger MIDI pitch."""
    return min(range(len(notes)), key=lambda i: (notes[i].confidence, -notes[i].midi, i))


def _options(
    notes: Sequence[QNote], tuning: Tuning, cost: FretCost, root: int | None
) -> list[_Option]:
    """Return the cheapest distinct voicings of ``notes``, power-chord shapes included."""
    pool = _voicings(notes, tuning, cost) + _power_shapes(notes, tuning, cost)
    best: dict[tuple[_Pick, ...], _Option] = {}
    for option in pool:
        if root is not None:
            option = _anchored(option, notes[0].midi, root, cost)
        current = best.get(option.assignment)
        if current is None or option.cost < current.cost:
            best[option.assignment] = option
    ranked = sorted(best.values(), key=lambda option: (option.cost, option.assignment))
    return ranked[: cost.max_states]


def _anchored(option: _Option, lowest_midi: int, root: int, cost: FretCost) -> _Option:
    """Charge ``bass_root_weight`` unless the lowest note is the bass root on a low string."""
    if lowest_midi % 12 == root and option.string in _POWER_ROOT_STRINGS:
        return option
    return replace(option, cost=option.cost + cost.bass_root_weight)


def _voicings(notes: Sequence[QNote], tuning: Tuning, cost: FretCost) -> list[_Option]:
    """Enumerate one-note-per-string voicings with a beam over the notes in pitch order."""
    beam: list[tuple[float, tuple[_Pick, ...], int, int | None, int | None]] = [
        (0.0, (), 0, None, None)
    ]
    for index, note in enumerate(notes):
        grown: list[tuple[float, tuple[_Pick, ...], int, int | None, int | None]] = []
        for value, picks, used, low, high in beam:
            for string, fret in candidates(note.midi, tuning):
                bit = 1 << string
                if used & bit:
                    continue
                if fret == 0:
                    grown.append(
                        (
                            value - cost.open_bonus,
                            picks + ((index, string, 0),),
                            used | bit,
                            low,
                            high,
                        )
                    )
                    continue
                new_low = fret if low is None else min(low, fret)
                new_high = fret if high is None else max(high, fret)
                if new_high - new_low > cost.max_span:
                    continue
                grown.append(
                    (value, picks + ((index, string, fret),), used | bit, new_low, new_high)
                )
        grown.sort(key=lambda item: (item[0], item[1]))
        beam = grown[:_BEAM_WIDTH]
    return [_option(list(picks), cost) for _, picks, _, _, _ in beam]


def _power_shapes(notes: Sequence[QNote], tuning: Tuning, cost: FretCost) -> list[_Option]:
    """Return root-fifth(-octave) shapes on strings s, s-1, s-2 that sound exactly these notes."""
    pitches = [note.midi for note in notes]
    root = pitches[0]
    if len(pitches) not in (2, 3) or pitches != [root, root + 7, root + 12][: len(pitches)]:
        return []
    shapes: list[_Option] = []
    for root_string in _POWER_ROOT_STRINGS:
        picks: list[_Pick] = []
        for offset, pitch in enumerate(pitches):
            string = root_string - offset
            fret = pitch - tuning.midi[string - 1]
            if not 0 <= fret <= DEFAULT_MAX_FRET:
                break
            picks.append((offset, string, fret))
        else:
            frets = [fret for _, _, fret in picks]
            if _span(frets) <= cost.max_span:
                shapes.append(_option(picks, cost, bonus=cost.power_chord_bonus))
    return shapes


def _option(picks: Sequence[_Pick], cost: FretCost, bonus: float = 0.0) -> _Option:
    """Build an option from placed notes, computing its static cost, window and anchor string."""
    ordered = tuple(sorted(picks, key=lambda pick: pick[1]))
    frets = [fret for _, _, fret in ordered]
    nonzero = [fret for fret in frets if fret > 0]
    open_count = len(frets) - len(nonzero)
    value = cost.span_weight * _span(frets) - cost.open_bonus * open_count - bonus
    hand = min(nonzero) if nonzero else None
    if hand is not None:
        value += cost.height_weight * hand
    lowest = min(ordered, key=lambda pick: pick[0])
    return _Option(
        assignment=ordered,
        cost=value,
        hand=hand,
        top=max(nonzero) if nonzero else None,
        string=lowest[1],
    )


def _span(frets: Sequence[int]) -> int:
    """Return the distance between the lowest and highest non-zero fret (0 if none)."""
    nonzero = [fret for fret in frets if fret > 0]
    return max(nonzero) - min(nonzero) if nonzero else 0


def _reach(hand: int | None, option: _Option, max_span: int) -> int:
    """Return how many frets ``option`` reaches outside the hand window at ``hand``.

    The window runs from one fret below the lowest note of the last voicing up to
    ``max_span`` frets above it. An all-open voicing or a phrase start has no window, so
    nothing is charged.
    """
    if hand is None or option.hand is None or option.top is None:
        return 0
    low = hand - _HAND_BELOW
    if option.top < low:
        return low - option.top
    return max(0, option.hand - (low + max_span))


def _transition(previous: _State | None, option: _Option, cost: FretCost) -> float:
    """Return the cost of reaching ``option`` from the previous ``(hand, string)`` state.

    An event whose frets fall inside the current hand window costs nothing to reach, so a
    phrase in one position and a phrase that shuffles inside a position are free. A voicing
    that reaches outside pays ``hand_position_weight`` per fret outside the window, plus
    ``hand_move_weight`` per fret the window slides and per fret the hand travels. Changing
    the anchor string costs ``string_weight``.
    """
    if previous is None or option.hand is None:
        return 0.0
    hand, string = previous
    shift = 0.0 if option.string == string else cost.string_weight
    reach = _reach(hand, option, cost.max_span)
    if reach == 0:
        return shift
    if hand is None:
        return shift
    return (
        shift
        + reach * (cost.hand_position_weight + cost.hand_move_weight)
        + abs(option.hand - hand) * cost.hand_move_weight
    )


def _reached_hand(hand: int | None, option: _Option, max_span: int) -> int | None:
    """Return the hand position after ``option``.

    The window only moves when a fret falls outside it, so the fingers can cover any fret
    inside it without moving the hand; an all-open voicing keeps the hand it found.
    """
    if hand is None or option.hand is None:
        return option.hand if hand is None else hand
    return hand if _reach(hand, option, max_span) == 0 else option.hand


_Entry = tuple[float, int, _State | None]


def _viterbi(pools: Sequence[Sequence[_Option]], cost: FretCost) -> list[int]:
    """Return the index of the chosen option for every slot, minimising the total cost.

    The DP state is ``(hand, string)``: the fret window start and the anchor string of the
    last voicing. An all-open voicing has no window of its own and keeps the hand (and the
    string) of the voicing before it, so the cost of the next fretted voicing is measured
    from the last real position.
    """
    if not pools:
        return []
    layers: list[dict[_State, _Entry]] = []
    first: dict[_State, _Entry] = {}
    for index, option in enumerate(pools[0]):
        _keep(first, (option.hand, option.string), option.cost, index, None)
    layers.append(first)
    for k in range(1, len(pools)):
        current: dict[_State, _Entry] = {}
        for index, option in enumerate(pools[k]):
            for state, (score, _, _) in layers[-1].items():
                hand, string = state
                value = score + option.cost + _transition(state, option, cost)
                reached: _State = (
                    _reached_hand(hand, option, cost.max_span),
                    option.string if option.hand is not None else string,
                )
                _keep(current, reached, value, index, state)
        layers.append(current)

    state = min(layers[-1], key=lambda key: _rank(key, layers[-1]))
    path = [0] * len(pools)
    for k in range(len(pools) - 1, -1, -1):
        _, index, previous = layers[k][state]
        path[k] = index
        if previous is None:
            break
        state = previous
    return path


def _rank(state: _State, entries: dict[_State, _Entry]) -> tuple[float, int, int]:
    """Order the final states by cost, then by the lowest hand position and anchor string.

    Two fingerings of the same phrase in two positions cost exactly the same, so the search has
    to break that tie: the lower position wins, which is also how a guitarist picks between
    them, and the string settles the rest for determinism.
    """
    hand, string = state
    return entries[state][0], -1 if hand is None else hand, string


def _keep(
    table: dict[_State, _Entry],
    state: _State,
    value: float,
    index: int,
    previous: _State | None,
) -> None:
    """Store a DP entry for ``state`` if it is the cheapest one seen so far."""
    current = table.get(state)
    if current is None or value < current[0]:
        table[state] = (value, index, previous)
