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
   string and the bass confirms the root's pitch class at the onset, the whole group moves
   down an octave. The bass is required because a quiet raw note at the lower pitch (even
   one rule 2 dropped) can be a subharmonic artefact of the note itself; it is only used,
   for single-note groups, as the extra evidence that makes a stack with two or more notes
   unnecessary. A single note therefore needs both the low raw note and the bass, or a
   stronger bass agreement with at least ``low_context_min_groups`` groups within
   ``low_context_sec`` that already sit an octave or more below it.
6. Stacks: a group whose intervals above its root all lie in ``power_stack_intervals``
   and that has a fifth or 12th collapses into the root, its fifth and, if present, the
   octave, whatever the relative loudness.
7. Power chords: a group made of the root, its fifth and optionally its octave is
   named ``"<root>5"`` with a sharp spelling; any other group gets ``None``.
8. Cap: keep at most ``max_notes_per_group`` notes, the strongest first (ties go to
   the lower MIDI pitch), and list the kept notes by MIDI ascending.

After rule 5 two neighbouring groups that a slow strum split (within ``strum_window_sec``)
are joined when together they form a power-chord stack (``merge_strums``).

Before grouping (after rules 1 and 2) three more pure filters remove transcription junk:

* Fragments: a short note whose pitch is repeated by a longer note starting within
  ``fragment_window_sec`` is an onset split in two and is merged into it.
* Blips: a short, weak note is dropped unless the same pitch recurs at least
  ``blip_min_repeats`` times within ``blip_support_sec`` (a tremolo is real, a one-off is noise).
* Semitone neighbours: a note one semitone from a louder note that starts with it, within
  ``semitone_window_sec``, is a spectral side lobe and is dropped.
* Octave ghosts: a note whose interval above another note is one of ``ghost_intervals``
  (the twelfth by default) is dropped when it starts within ``ghost_onset_window_sec`` of it,
  however loud it is, unless the lower note also has a fifth or twelfth (a power-chord stack,
  which rules 5 to 7 handle); a twelfth is only dropped when clearly quieter than its root.
  A quieter note more than ``ghost_far_semitones`` above a note that starts with it (a high
  attack partial) is dropped too, and so is a quiet note a ghost interval above one that is
  still ringing, within ``ghost_ring_sec``, or that arrives up to ``ghost_near_sec`` before it.
  Octaves are left alone by default: on real recordings a note an octave above another one is
  usually a played octave line, so dropping it cost more true notes than it removed ghosts.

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
_TWELFTH_INTERVAL = 19
_FOLD = {19: 7, 24: 12}
_SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


@dataclass(frozen=True)
class CleanupParams:
    """Thresholds and limits used by ``clean_notes``."""

    min_duration_sec: float = 0.10
    min_amplitude: float = 0.1
    group_window_sec: float = 0.03
    harmonic_intervals: tuple[int, ...] = (12, 19, 24)
    harmonic_amplitude_ratio: float = 0.6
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
    merge_strums: bool = True
    strum_window_sec: float = 0.2
    drop_fragments: bool = True
    fragment_max_duration_sec: float = 0.2
    fragment_window_sec: float = 0.2
    fragment_min_length_ratio: float = 4.0
    fragment_attack_sec: float = 0.1
    drop_blips: bool = True
    blip_max_duration_sec: float = 0.15
    blip_max_amplitude: float = 0.4
    blip_support_sec: float = 0.35
    blip_min_repeats: int = 2
    drop_semitone_neighbours: bool = True
    semitone_window_sec: float = 0.06
    drop_octave_ghosts: bool = True
    # Only the twelfth by default: a same-onset octave is often a played octave dyad on real
    # recordings, and dropping it cost more true notes than it removed ghosts (step 45).
    ghost_intervals: tuple[int, ...] = (19,)
    ghost_onset_window_sec: float = 0.06
    ghost_twelfth_amplitude_ratio: float = 0.6
    ghost_far_semitones: int = 24
    # A note that only starts while its root rings is usually a played note; the ghost
    # intervals above (the twelfth) still catch a decaying string's own partial.
    ghost_near_sec: float = 0.25
    ghost_ring_sec: float = 2.0
    ghost_ring_max_amplitude: float = 0.5
    ghost_ring_amplitude_ratio: float = 0.9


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
    quality = _filter_quality(registered, params)
    if params.drop_fragments:
        quality = _drop_fragments(quality, params)
    if params.drop_blips:
        quality = _drop_blips(quality, params)
    if params.drop_semitone_neighbours:
        quality = _drop_semitone_neighbours(quality, params)
    if params.drop_octave_ghosts:
        quality = _drop_octave_ghosts(quality, params)
    pending: list[tuple[float, list[RawNote]]] = []
    for group in _group_by_onset(quality, params.group_window_sec):
        kept = _remove_false_harmonics(group, params)
        if kept:
            pending.append((group[0].start, kept))
    if params.recover_low_root:
        lows = _LowEvidence(
            registered, params.low_root_onset_window_sec, params.low_root_min_amplitude
        )
        pending = _recover_low_roots(pending, min(tuning.midi), lows, bass, params)
    if params.merge_strums:
        pending = _merge_strums(pending, params)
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


def _drop_fragments(notes: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Merge short notes into the longer note of the same pitch that they are the start of.

    A fragment up to ``fragment_attack_sec`` before the long note lends it its earlier
    onset; a farther one is only dropped. The louder amplitude is always kept.
    """
    result = list(notes)
    dropped: set[int] = set()
    for index, note in enumerate(notes):
        length = note.end - note.start
        if length >= params.fragment_max_duration_sec - _EPSILON:
            continue
        for other_index, other in enumerate(notes):
            if (
                other_index == index
                or other_index in dropped
                or other.midi != note.midi
                or not -0.05 <= other.start - note.start <= params.fragment_window_sec + _EPSILON
                or other.end - other.start < params.fragment_min_length_ratio * length - _EPSILON
            ):
                continue
            near = other.start - note.start <= params.fragment_attack_sec + _EPSILON
            result[other_index] = RawNote(
                start=min(note.start, other.start) if near else other.start,
                end=max(note.end, other.end),
                midi=note.midi,
                amplitude=max(note.amplitude, other.amplitude),
            )
            dropped.add(index)
            break
    return [note for index, note in enumerate(result) if index not in dropped]


def _drop_blips(notes: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Drop short, weak notes whose pitch does not recur nearby (tremolo notes recur)."""
    kept: list[RawNote] = []
    for note in notes:
        length = note.end - note.start
        is_blip = (
            length < params.blip_max_duration_sec - _EPSILON
            and note.amplitude < params.blip_max_amplitude - _EPSILON
        )
        repeats = sum(
            1
            for other in notes
            if other is not note
            and other.midi == note.midi
            and abs(other.start - note.start) <= params.blip_support_sec + _EPSILON
        )
        if is_blip and repeats < params.blip_min_repeats:
            continue
        kept.append(note)
    return kept


def _drop_semitone_neighbours(notes: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Drop a note one semitone from a louder note that starts with it (a spectral side lobe)."""
    return [
        note
        for note in notes
        if not any(
            other is not note
            and abs(other.midi - note.midi) == 1
            and abs(other.start - note.start) <= params.semitone_window_sec + _EPSILON
            and other.amplitude > note.amplitude
            for other in notes
        )
    ]


def _drop_octave_ghosts(notes: list[RawNote], params: CleanupParams) -> list[RawNote]:
    """Drop octave, twelfth and double-octave ghosts of a lower note, even loud ones.

    A ghost starting with its root (``ghost_onset_window_sec``) goes whatever its loudness,
    unless the root also has a fifth at that onset: that is a power-chord stack and is
    left to the stack rules. A quiet ghost that starts while its root still rings goes too.
    """
    kept: list[RawNote] = []
    for note in notes:
        if any(_is_ghost_of(note, root, notes, params) for root in notes if root is not note):
            continue
        kept.append(note)
    return kept


def _is_ghost_of(
    note: RawNote, root: RawNote, notes: Sequence[RawNote], params: CleanupParams
) -> bool:
    """Return True if ``note`` is a ghost of ``root`` under the rules of ``_drop_octave_ghosts``."""
    offset = note.start - root.start
    if (
        note.midi - root.midi > params.ghost_far_semitones
        and abs(offset) <= params.ghost_onset_window_sec + _EPSILON
        and note.amplitude < root.amplitude
    ):
        return True
    if note.midi - root.midi not in params.ghost_intervals:
        return False
    if abs(offset) <= params.ghost_onset_window_sec + _EPSILON:
        cluster = [
            other
            for other in notes
            if other is not note
            and abs(other.start - root.start) <= params.ghost_onset_window_sec + _EPSILON
        ]
        if any(other.midi - root.midi == _FIFTH_INTERVAL for other in cluster):
            return False
        if note.midi - root.midi == _TWELFTH_INTERVAL:
            # A quiet twelfth is a harmonic of one note; a comparable one is a stack that
            # rule 6 turns into a power chord.
            return note.amplitude < params.ghost_twelfth_amplitude_ratio * root.amplitude
        return not any(other.midi - root.midi == _TWELFTH_INTERVAL for other in cluster)
    rings = 0.0 < offset <= params.ghost_ring_sec + _EPSILON and note.start <= root.end
    arrives_just_before = -params.ghost_near_sec - _EPSILON <= offset <= 0.0
    return (
        (rings or arrives_just_before)
        and note.amplitude <= params.ghost_ring_max_amplitude + _EPSILON
        and note.amplitude <= params.ghost_ring_amplitude_ratio * root.amplitude + _EPSILON
    )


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


def _merge_strums(
    pending: list[tuple[float, list[RawNote]]], params: CleanupParams
) -> list[tuple[float, list[RawNote]]]:
    """Join two groups that a slow strum split into one power-chord group.

    Two neighbouring groups starting within ``strum_window_sec`` become one group when
    together they form a power-chord stack with a fifth (root, fifth, octaves) and
    neither group has a fifth on its own.
    """
    result: list[tuple[float, list[RawNote]]] = []
    for onset, group in pending:
        if result:
            last_onset, last_group = result[-1]
            union = last_group + group
            root = min(note.midi for note in union)
            offsets = {note.midi - root for note in union}
            if (
                onset - last_onset <= params.strum_window_sec + _EPSILON
                and _FIFTH_INTERVAL in offsets
                and offsets <= set(params.power_stack_intervals)
                and not _has_fifth(last_group)
                and not _has_fifth(group)
            ):
                result[-1] = (last_onset, union)
                continue
        result.append((onset, group))
    return result


def _has_fifth(group: Sequence[RawNote]) -> bool:
    """Return True if a note of ``group`` sits a perfect fifth above another one."""
    midis = {note.midi for note in group}
    return any(midi + _FIFTH_INTERVAL in midis for midi in midis)


def _recover_low_roots(
    pending: list[tuple[float, list[RawNote]]],
    lowest_string: int,
    lows: _LowEvidence,
    bass: BassTrack | None,
    params: CleanupParams,
) -> list[tuple[float, list[RawNote]]]:
    """Rule 5: move harmonic stacks down an octave when a lower root is evidenced.

    Pass one lowers a stack that the bass confirms when it has at least two notes or a raw
    note an octave below near its onset. The bass is required: the raw low note alone can be
    a subharmonic artefact of the note being lowered. Pass two lowers a single note that
    agrees strongly with the bass when enough groups nearby were already low.
    """
    result: list[tuple[float, list[RawNote]]] = []
    for onset, group in pending:
        root = min(note.midi for note in group)
        confirmed = (
            _can_lower(group, lowest_string, params)
            and _bass_confirms(bass, onset, root, params.bass_min_share)
            and (len(group) >= 2 or lows.has_note(root - 12, onset))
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
