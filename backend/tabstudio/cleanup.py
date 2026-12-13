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
5. Low root: a harmonic stack of a distorted power chord (root, fifth, octaves, 12th) is
   often transcribed one octave too high because the guitar stem is low-cut. When the
   stack's root is within ``low_root_max_midi``, the result stays on or above the lowest
   string and there is evidence for the lower root, the whole group moves down an octave.
   Evidence is a raw note at the lower pitch near the onset (even a quiet or short one that
   rule 2 dropped) or, for stacks with at least two notes, a ``BassTrack`` whose strongest
   pitch class at the onset equals the root's pitch class. A single note needs a stronger
   bass agreement and at least ``low_context_min_groups`` groups within
   ``low_context_sec`` that already sit an octave or more below it.
6. Stacks: a group whose intervals above its root all lie in ``power_stack_intervals``
   and that has a fifth or 12th collapses into the root, its fifth and, if present, the
   octave, whatever the relative loudness.
7. Power chords: a group made of the root, its fifth and optionally its octave is
   named ``"<root>5"`` with a sharp spelling; any other group gets ``None``.
8. Cap: keep at most ``max_notes_per_group`` notes, the strongest first (ties go to
   the lower MIDI pitch), and list the kept notes by MIDI ascending.

Empty groups are dropped and the result is sorted by group time.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace

from tabstudio.bass_track import BassTrack
from tabstudio.song_model import Tuning
from tabstudio.transcription import RawNote

_EPSILON = 1e-9
_FIFTH_INTERVAL = 7
_FOLD = {19: 7, 24: 12}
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
    collapse_power_stacks: bool = True
    power_stack_intervals: tuple[int, ...] = (0, 7, 12, 19, 24)
    recover_low_root: bool = True
    low_root_max_midi: int = 55
    low_root_onset_window_sec: float = 0.06
    low_root_min_amplitude: float = 0.03
    bass_min_share: float = 0.15
    bass_single_min_share: float = 0.2
    low_context_sec: float = 1.0
    low_context_min_groups: int = 2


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
    *,
    bass: BassTrack | None = None,
) -> list[NoteGroup]:
    """Turn raw transcription notes into time-ordered note groups for ``tuning``.

    ``bass`` is optional pitch-class evidence from the bass stem used by rule 5.
    """
    registered = _filter_register(raw, tuning, params)
    pending: list[tuple[float, list[RawNote]]] = []
    for group in _group_by_onset(_filter_quality(registered, params), params.group_window_sec):
        kept = _remove_false_harmonics(group, params)
        if kept:
            pending.append((group[0].start, kept))
    if params.recover_low_root:
        lows = _LowEvidence(
            registered, params.low_root_onset_window_sec, params.low_root_min_amplitude
        )
        pending = _recover_low_roots(pending, min(tuning.midi), lows, bass, params)
    groups: list[NoteGroup] = []
    for onset, kept in pending:
        if params.collapse_power_stacks:
            kept = _collapse_stack(kept, params)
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


class _LowEvidence:
    """Index of the register-filtered raw notes by onset, used to look for a lower root."""

    def __init__(self, notes: Sequence[RawNote], window_sec: float, min_amplitude: float) -> None:
        ordered = sorted(notes, key=lambda note: note.start)
        self._notes = ordered
        self._starts = [note.start for note in ordered]
        self._window = window_sec
        self._min_amplitude = min_amplitude

    def has_note(self, midi: int, onset: float) -> bool:
        """Return True if a raw note of pitch ``midi`` starts near ``onset``."""
        low = bisect_left(self._starts, onset - self._window - _EPSILON)
        high = bisect_right(self._starts, onset + self._window + _EPSILON)
        return any(
            note.midi == midi and note.amplitude >= self._min_amplitude - _EPSILON
            for note in self._notes[low:high]
        )


def _in_stack(group: Sequence[RawNote], params: CleanupParams) -> bool:
    """Return True if every note lies a ``power_stack_intervals`` step above the lowest note."""
    root = min(note.midi for note in group)
    return all(note.midi - root in params.power_stack_intervals for note in group)


def _recover_low_roots(
    pending: list[tuple[float, list[RawNote]]],
    lowest_string: int,
    lows: _LowEvidence,
    bass: BassTrack | None,
    params: CleanupParams,
) -> list[tuple[float, list[RawNote]]]:
    """Rule 5: move harmonic stacks down an octave when a lower root is evidenced.

    Pass one lowers a stack that has a raw note an octave below near its onset, or that has
    at least two notes and agrees with the bass pitch class. Pass two lowers a single note
    that agrees strongly with the bass when enough groups nearby were already low.
    """
    result: list[tuple[float, list[RawNote]]] = []
    for onset, group in pending:
        root = min(note.midi for note in group)
        confirmed = _can_lower(group, lowest_string, params) and (
            lows.has_note(root - 12, onset)
            or (len(group) >= 2 and _bass_confirms(bass, onset, root, params.bass_min_share))
        )
        result.append((onset, _lowered(group) if confirmed else group))
    onsets = [onset for onset, _ in result]
    roots = [min(note.midi for note in group) for _, group in result]
    for index, (onset, group) in enumerate(result):
        root = roots[index]
        if len(group) != 1 or not _can_lower(group, lowest_string, params):
            continue
        if not _bass_confirms(bass, onset, root, params.bass_single_min_share):
            continue
        low = bisect_left(onsets, onset - params.low_context_sec)
        high = bisect_right(onsets, onset + params.low_context_sec)
        anchors = sum(1 for other in roots[low:high] if other <= root - 12)
        if anchors >= params.low_context_min_groups:
            result[index] = (onset, _lowered(group))
    return result


def _can_lower(group: Sequence[RawNote], lowest_string: int, params: CleanupParams) -> bool:
    """Return True if ``group`` is a harmonic stack whose octave-lower copy is playable."""
    root = min(note.midi for note in group)
    return (
        params.recover_low_root
        and root <= params.low_root_max_midi
        and root - 12 >= lowest_string
        and _in_stack(group, params)
    )


def _lowered(group: Sequence[RawNote]) -> list[RawNote]:
    """Return ``group`` transposed down one octave."""
    return [replace(note, midi=note.midi - 12) for note in group]


def _bass_confirms(bass: BassTrack | None, onset: float, root: int, min_share: float) -> bool:
    """Return True if the bass plays the pitch class of ``root`` at ``onset``."""
    if bass is None:
        return False
    found = bass.dominant_pitch_class(onset)
    if found is None:
        return False
    pitch_class, share = found
    return pitch_class == root % 12 and share >= min_share - _EPSILON


def _collapse_stack(group: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Rule 6: reduce a harmonic stack with a fifth to root, fifth and optional octave."""
    root = min(note.midi for note in group)
    offsets = {note.midi - root for note in group}
    folded = {_FOLD.get(offset, offset) for offset in offsets}
    if not _in_stack(group, params) or _FIFTH_INTERVAL not in folded:
        return group
    result: list[RawNote] = []
    for target in sorted(folded):
        parts = [note for note in group if _FOLD.get(note.midi - root, note.midi - root) == target]
        result.append(
            RawNote(
                start=min(note.start for note in parts),
                end=max(note.end for note in parts),
                midi=root + target,
                amplitude=max(note.amplitude for note in parts),
            )
        )
    return result


def _power_chord_name(group: list[RawNote], params: CleanupParams) -> str | None:
    """Rule 7: name a root-fifth(-octave) group such as ``"E5"``, otherwise return None."""
    root = min(note.midi for note in group)
    offsets = {note.midi - root for note in group}
    allowed = {0, *params.power_chord_intervals}
    if _FIFTH_INTERVAL not in offsets or not offsets <= allowed:
        return None
    return f"{_SHARP_NAMES[root % 12]}5"


def _cap_group(group: list[RawNote], limit: int) -> tuple[RawNote, ...]:
    """Rule 8: keep the strongest notes up to ``limit`` and list them by MIDI pitch."""
    strongest = sorted(group, key=lambda note: (-note.amplitude, note.midi))[:limit]
    return tuple(
        sorted(strongest, key=lambda note: (note.midi, note.start, note.end, note.amplitude))
    )
