"""Quantize note groups onto the sixteenth-note grid of a beat grid.

``quantize`` maps every note group to a sixteenth position of the beat grid,
merges the groups that land on the same sixteenth, gives each onset a duration
that stops at the next onset or at the barline, and fills silences with rests.
The functions are pure and deterministic and do no I/O.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass

from tabstudio.beats import BeatGrid
from tabstudio.cleanup import NoteGroup
from tabstudio.song_model import ALLOWED_DUR16

__all__ = ["QEvent", "QMeasure", "QNote", "quantize"]

SEPARATE_ONSET_SEC = 0.09
_SIXTEENTHS_PER_BEAT = 4
_MAX_NOTES_PER_EVENT = 6
_DURATIONS_DESC: tuple[int, ...] = tuple(sorted(ALLOWED_DUR16, reverse=True))


@dataclass(frozen=True)
class QNote:
    """A quantized note: MIDI pitch, onset time in seconds and confidence (raw amplitude)."""

    midi: int
    t_onset: float
    confidence: float


@dataclass(frozen=True)
class QEvent:
    """A slot starting at ``pos16`` and lasting ``dur16`` sixteenths; no notes means a rest."""

    pos16: int
    dur16: int
    chord_name: str | None
    notes: tuple[QNote, ...]


@dataclass(frozen=True)
class QMeasure:
    """One bar of quantized events, starting at ``start_beat`` in the beat grid."""

    index: int
    start_beat: int
    events: tuple[QEvent, ...]


# A merged onset: global sixteenth position, notes and the chord name of the event.
_Onset = tuple[int, tuple[QNote, ...], str | None]


def quantize(groups: Sequence[NoteGroup], grid: BeatGrid) -> list[QMeasure]:
    """Quantize note groups onto the sixteenth grid of ``grid``, one QMeasure per whole bar.

    Groups outside the measured span and groups without notes are dropped. The result
    has ``len(grid.beats) // grid.beats_per_bar`` measures, or none if the grid is too short.
    """
    beats_per_bar = grid.beats_per_bar
    times = [beat.t for beat in grid.beats]
    measure_count = len(times) // beats_per_bar
    if measure_count == 0 or len(times) < 2:
        return []
    bar16 = beats_per_bar * _SIXTEENTHS_PER_BEAT
    total16 = measure_count * bar16

    buckets: dict[int, list[NoteGroup]] = {}
    last_pos: int | None = None
    last_time = 0.0
    for group in sorted(groups, key=lambda item: item.t):
        if not group.notes:
            continue
        pos = _grid_pos16(group.t, times)
        if (
            last_pos is not None
            and pos <= last_pos
            and last_pos + 1 - pos <= 1
            and group.t - last_time > SEPARATE_ONSET_SEC
            and last_pos + 1 < total16
        ):
            # Clearly separate onsets must not become one chord: move to the next sixteenth.
            pos = last_pos + 1
        if 0 <= pos < total16:
            buckets.setdefault(pos, []).append(group)
            last_pos = pos
            last_time = group.t

    onsets: list[_Onset] = []
    for pos in sorted(buckets):
        notes, chord_name = _merge(buckets[pos])
        onsets.append((pos, notes, chord_name))

    measures: list[QMeasure] = []
    cursor = 0
    for index in range(measure_count):
        start = index * bar16
        end = start + bar16
        local: list[_Onset] = []
        while cursor < len(onsets) and onsets[cursor][0] < end:
            local.append(onsets[cursor])
            cursor += 1
        measures.append(
            QMeasure(
                index=index,
                start_beat=index * beats_per_bar,
                events=_measure_events(start, end, local),
            )
        )
    return measures


def _grid_pos16(t: float, times: Sequence[float]) -> int:
    """Return the global sixteenth nearest to ``t``, interpolating between beats.

    Times before the first beat or after the last beat use the first or last interval.
    """
    last_interval = len(times) - 2
    index = min(max(bisect_right(times, t) - 1, 0), last_interval)
    quarter = index + (t - times[index]) / (times[index + 1] - times[index])
    return math.floor(quarter * _SIXTEENTHS_PER_BEAT + 0.5)


def _merge(groups: Sequence[NoteGroup]) -> tuple[tuple[QNote, ...], str | None]:
    """Union the notes of groups that share a sixteenth and choose the event's chord name."""
    best: dict[int, QNote] = {}
    for group in groups:
        for note in group.notes:
            candidate = QNote(midi=note.midi, t_onset=note.start, confidence=note.amplitude)
            current = best.get(candidate.midi)
            if current is None or _rank(candidate) < _rank(current):
                best[candidate.midi] = candidate
    strongest = sorted(best.values(), key=lambda note: (-note.confidence, note.midi))
    notes = tuple(sorted(strongest[:_MAX_NOTES_PER_EVENT], key=lambda note: note.midi))
    return notes, _chord_name(groups, notes)


def _rank(note: QNote) -> tuple[float, float]:
    """Order notes of one pitch: higher confidence first, then earlier onset."""
    return (-note.confidence, note.t_onset)


def _chord_name(groups: Sequence[NoteGroup], notes: tuple[QNote, ...]) -> str | None:
    """Return the name of the loudest named group if its notes match the merged notes."""
    named = [group for group in groups if group.chord_name is not None]
    if not named:
        return None
    chosen = max(named, key=lambda group: sum(note.amplitude for note in group.notes))
    if {note.midi for note in chosen.notes} != {note.midi for note in notes}:
        return None
    return chosen.chord_name


def _measure_events(start: int, end: int, onsets: Sequence[_Onset]) -> tuple[QEvent, ...]:
    """Build the contiguous events of the bar spanning global sixteenths ``[start, end)``."""
    events: list[QEvent] = []
    lead_end = onsets[0][0] if onsets else end
    position = start
    for dur in _greedy_pieces(lead_end - start):
        events.append(_rest(position - start, dur))
        position += dur
    for index, (onset, notes, chord_name) in enumerate(onsets):
        span_end = onsets[index + 1][0] if index + 1 < len(onsets) else end
        pieces = _greedy_pieces(span_end - onset)
        events.append(
            QEvent(pos16=onset - start, dur16=pieces[0], chord_name=chord_name, notes=notes)
        )
        position = onset + pieces[0]
        for dur in pieces[1:]:
            events.append(_rest(position - start, dur))
            position += dur
    return tuple(events)


def _greedy_pieces(span: int) -> list[int]:
    """Split ``span`` sixteenths into allowed durations, always taking the largest that fits."""
    pieces: list[int] = []
    remaining = span
    while remaining > 0:
        step = next(dur for dur in _DURATIONS_DESC if dur <= remaining)
        pieces.append(step)
        remaining -= step
    return pieces


def _rest(pos16: int, dur16: int) -> QEvent:
    """Return a rest event."""
    return QEvent(pos16=pos16, dur16=dur16, chord_name=None, notes=())
