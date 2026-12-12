"""Assign guitar string and fret positions to quantized events.

``candidates`` lists the frets that sound a MIDI pitch. ``assign_positions`` picks one
playable voicing per event with a Viterbi search over the sounding events of a song,
offering power-chord shapes as extra voicings. Notes that cannot be played are dropped
instead of raising. The functions are pure and deterministic and do no I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tabstudio.quantize import QEvent, QMeasure, QNote
from tabstudio.song_model import Event, Measure, Note, Tuning

__all__ = ["FretCost", "assign_positions", "candidates"]

DEFAULT_MAX_FRET = 22
_MAX_NOTES_PER_EVENT = 6
_BEAM_WIDTH = 200
_POWER_ROOT_STRINGS = (6, 5, 4)

# One placed note of a voicing: (index into the event's notes, string, fret).
_Pick = tuple[int, int, int]


@dataclass(frozen=True)
class FretCost:
    """Weights of the fingering cost model and the limits of the state search.

    Lower cost is better. Frets cost ``height_weight`` each, open strings earn
    ``open_bonus``, the fret span of a voicing costs ``span_weight`` per fret, a hand move
    costs ``hand_move_weight`` per fret, and a power-chord shape earns ``power_chord_bonus``.
    """

    height_weight: float = 1.0
    span_weight: float = 1.0
    open_bonus: float = 0.5
    hand_move_weight: float = 1.0
    power_chord_bonus: float = 20.0
    max_states: int = 50
    max_span: int = 4


@dataclass(frozen=True)
class _Option:
    """A voicing of one event: placed notes sorted by string, static cost and hand position."""

    assignment: tuple[_Pick, ...]
    cost: float
    hand: int | None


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
    qmeasures: Sequence[QMeasure], tuning: Tuning, cost: FretCost = FretCost()
) -> list[Measure]:
    """Choose a string and fret for every note of the quantized measures.

    Events that cannot be played in full lose their weakest notes until they can; events
    with no playable note left become rests. Rests and measure fields pass through unchanged.
    """
    slots: list[_Slot] = []
    for m_index, measure in enumerate(qmeasures):
        for e_index, event in enumerate(measure.events):
            if not event.notes:
                continue
            notes, options = _resolve(event, tuning, cost)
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


def _output_event(event: QEvent, notes: tuple[Note, ...]) -> Event:
    """Build the output event; an event without placed notes is a rest."""
    return Event(
        pos16=event.pos16,
        dur16=event.dur16,
        chord_name=event.chord_name if notes else None,
        notes=notes,
    )


def _resolve(
    event: QEvent, tuning: Tuning, cost: FretCost
) -> tuple[tuple[QNote, ...], tuple[_Option, ...]]:
    """Drop unplayable notes until the event has a voicing; return kept notes and voicings."""
    notes = sorted(event.notes, key=lambda note: (note.midi, note.t_onset))
    notes = [note for note in notes if candidates(note.midi, tuning)]
    while len(notes) > _MAX_NOTES_PER_EVENT:
        notes.pop(_weakest(notes))
    while notes:
        options = _options(notes, tuning, cost)
        if options:
            return tuple(notes), tuple(options)
        notes.pop(_weakest(notes))
    return (), ()


def _weakest(notes: Sequence[QNote]) -> int:
    """Index of the note to drop: lowest confidence, then the larger MIDI pitch."""
    return min(range(len(notes)), key=lambda i: (notes[i].confidence, -notes[i].midi, i))


def _options(notes: Sequence[QNote], tuning: Tuning, cost: FretCost) -> list[_Option]:
    """Return the cheapest distinct voicings of ``notes``, power-chord shapes included."""
    pool = _voicings(notes, tuning, cost) + _power_shapes(notes, tuning, cost)
    best: dict[tuple[_Pick, ...], _Option] = {}
    for option in pool:
        current = best.get(option.assignment)
        if current is None or option.cost < current.cost:
            best[option.assignment] = option
    ranked = sorted(best.values(), key=lambda option: (option.cost, option.assignment))
    return ranked[: cost.max_states]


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
                    (
                        value + cost.height_weight * fret,
                        picks + ((index, string, fret),),
                        used | bit,
                        new_low,
                        new_high,
                    )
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
    """Build an option from placed notes, computing its static cost and hand position."""
    ordered = tuple(sorted(picks, key=lambda pick: pick[1]))
    frets = [fret for _, _, fret in ordered]
    nonzero = [fret for fret in frets if fret > 0]
    open_count = len(frets) - len(nonzero)
    value = (
        cost.height_weight * sum(nonzero)
        + cost.span_weight * _span(frets)
        - cost.open_bonus * open_count
        - bonus
    )
    return _Option(assignment=ordered, cost=value, hand=min(nonzero) if nonzero else None)


def _span(frets: Sequence[int]) -> int:
    """Return the distance between the lowest and highest non-zero fret (0 if none)."""
    nonzero = [fret for fret in frets if fret > 0]
    return max(nonzero) - min(nonzero) if nonzero else 0


def _transition(previous: int | None, current: int | None, cost: FretCost) -> float:
    """Return the hand-move cost; an open-string voicing (no hand position) costs nothing."""
    if previous is None or current is None:
        return 0.0
    return cost.hand_move_weight * abs(current - previous)


_Entry = tuple[float, int, int | None]


def _viterbi(pools: Sequence[Sequence[_Option]], cost: FretCost) -> list[int]:
    """Return the index of the chosen option for every slot, minimising the total cost.

    The DP state is the effective hand position: an all-open voicing keeps the hand of
    the voicing before it, so the hand-move cost of the next fretted voicing is measured
    from the last fretted position.
    """
    if not pools:
        return []
    layers: list[dict[int | None, _Entry]] = []
    first: dict[int | None, _Entry] = {}
    for index, option in enumerate(pools[0]):
        _keep(first, option.hand, option.cost, index, None)
    layers.append(first)
    for k in range(1, len(pools)):
        current: dict[int | None, _Entry] = {}
        for index, option in enumerate(pools[k]):
            for hand, (score, _, _) in layers[-1].items():
                value = score + _transition(hand, option.hand, cost) + option.cost
                outgoing = option.hand if option.hand is not None else hand
                _keep(current, outgoing, value, index, hand)
        layers.append(current)

    hand = min(layers[-1], key=lambda key: layers[-1][key][0])
    path = [0] * len(pools)
    for k in range(len(pools) - 1, -1, -1):
        _, index, previous = layers[k][hand]
        path[k] = index
        hand = previous
    return path


def _keep(
    table: dict[int | None, _Entry],
    hand: int | None,
    value: float,
    index: int,
    previous: int | None,
) -> None:
    """Store a DP entry for ``hand`` if it is the cheapest one seen so far."""
    current = table.get(hand)
    if current is None or value < current[0]:
        table[hand] = (value, index, previous)
