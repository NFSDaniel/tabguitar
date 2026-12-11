"""Cleanup of raw Basic Pitch notes into note groups for the tab pipeline.

The functions are pure and deterministic and do no I/O. ``clean_notes`` applies
these rules in this order:

1. Register: keep notes whose MIDI pitch lies between the lowest open string and
   the highest open string plus ``max_fret`` (both inclusive).
2. Quality: drop notes shorter than ``min_duration_sec`` or quieter than
   ``min_amplitude`` (both thresholds inclusive).
3. Grouping: sort by onset and start a new group when a note starts more than
   ``group_window_sec`` after the group's first onset.
4. Harmonics: inside a group, remove a note that sits one of ``harmonic_intervals``
   above a louder note and has an amplitude below ``harmonic_amplitude_ratio`` times
   the louder amplitude. All comparisons use the group as it was before this rule.
5. Power chords: a group made of the root, its fifth and optionally its octave is
   named ``"<root>5"`` with a sharp spelling; any other group gets ``None``.
6. Cap: keep at most ``max_notes_per_group`` notes, the strongest first (ties go to
   the lower MIDI pitch), and list the kept notes by MIDI ascending.

Empty groups are dropped and the result is sorted by group time.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tabstudio.song_model import Tuning
from tabstudio.transcription import RawNote

_EPSILON = 1e-9
_FIFTH_INTERVAL = 7
_SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


@dataclass(frozen=True)
class CleanupParams:
    """Thresholds and limits used by ``clean_notes``."""

    min_duration_sec: float = 0.06
    min_amplitude: float = 0.1
    group_window_sec: float = 0.03
    harmonic_intervals: tuple[int, ...] = (12, 19, 24)
    harmonic_amplitude_ratio: float = 0.5
    power_chord_intervals: tuple[int, ...] = (7, 12)
    max_notes_per_group: int = 6
    max_fret: int = 22


@dataclass(frozen=True)
class NoteGroup:
    """Notes that sound together: ``t`` is the earliest onset and ``notes`` are sorted by MIDI."""

    t: float
    notes: tuple[RawNote, ...]
    chord_name: str | None


def clean_notes(
    raw: Sequence[RawNote],
    tuning: Tuning,
    params: CleanupParams = CleanupParams(),
) -> list[NoteGroup]:
    """Turn raw transcription notes into time-ordered note groups for ``tuning``."""
    notes = _filter_register(raw, tuning, params)
    notes = _filter_quality(notes, params)
    groups: list[NoteGroup] = []
    for group in _group_by_onset(notes, params.group_window_sec):
        onset = group[0].start
        kept = _remove_false_harmonics(group, params)
        if not kept:
            continue
        chord_name = _power_chord_name(kept, params)
        capped = _cap_group(kept, params.max_notes_per_group)
        groups.append(NoteGroup(t=onset, notes=capped, chord_name=chord_name))
    return sorted(groups, key=lambda group: group.t)


def _filter_register(
    raw: Sequence[RawNote], tuning: Tuning, params: CleanupParams
) -> list[RawNote]:
    """Rule 1: keep notes inside the playable range of the tuning."""
    lowest = min(tuning.midi)
    highest = max(tuning.midi) + params.max_fret
    return [note for note in raw if lowest <= note.midi <= highest]


def _filter_quality(notes: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Rule 2: keep notes that are long and loud enough."""
    return [
        note
        for note in notes
        if note.end - note.start >= params.min_duration_sec - _EPSILON
        and note.amplitude >= params.min_amplitude - _EPSILON
    ]


def _group_by_onset(notes: list[RawNote], window_sec: float) -> list[list[RawNote]]:
    """Rule 3: split the notes into groups that start within ``window_sec`` of their first onset."""
    ordered = sorted(notes, key=lambda note: (note.start, note.midi, note.end, note.amplitude))
    groups: list[list[RawNote]] = []
    for note in ordered:
        if groups and note.start - groups[-1][0].start <= window_sec + _EPSILON:
            groups[-1].append(note)
        else:
            groups.append([note])
    return groups


def _remove_false_harmonics(group: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Rule 4: drop octave-like ghosts of louder notes in the same group."""
    return [note for note in group if not _is_false_harmonic(note, group, params)]


def _is_false_harmonic(note: RawNote, group: list[RawNote], params: CleanupParams) -> bool:
    """Return True if a louder note in ``group`` lies a harmonic interval below ``note``."""
    for other in group:
        if other.amplitude <= note.amplitude:
            continue
        if note.midi - other.midi not in params.harmonic_intervals:
            continue
        threshold = params.harmonic_amplitude_ratio * other.amplitude
        if note.amplitude < threshold - _EPSILON:
            return True
    return False


def _power_chord_name(group: list[RawNote], params: CleanupParams) -> str | None:
    """Rule 5: name a root-fifth(-octave) group such as ``"E5"``, otherwise return None."""
    root = min(note.midi for note in group)
    offsets = {note.midi - root for note in group}
    allowed = {0, *params.power_chord_intervals}
    if _FIFTH_INTERVAL not in offsets or not offsets <= allowed:
        return None
    return f"{_SHARP_NAMES[root % 12]}5"


def _cap_group(group: list[RawNote], limit: int) -> tuple[RawNote, ...]:
    """Rule 6: keep the strongest notes up to ``limit`` and list them by MIDI pitch."""
    strongest = sorted(group, key=lambda note: (-note.amplitude, note.midi))[:limit]
    return tuple(
        sorted(strongest, key=lambda note: (note.midi, note.start, note.end, note.amplitude))
    )
