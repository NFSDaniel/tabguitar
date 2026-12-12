"""Render a song as alphaTex for alphaTab 1.9.0, using only the verified Spike B subset.

The output uses the header ``\\title``, ``\\artist``, ``\\tempo`` and ``\\tuning``, a lone
``.`` line, notes ``fret.string.duration``, chords ``(fret.string fret.string).duration``,
rests ``r.duration`` and bar lines ``|``. Each event becomes exactly one beat, in order.
Strings are numbered 1 (thin) to 6 (thick), as in plan.md §4.4 and the sync fixture.
"""

from __future__ import annotations

import unicodedata

from tabstudio.song_model import Event, Song

_PITCH_CLASSES: tuple[str, ...] = (
    "c",
    "c#",
    "d",
    "d#",
    "e",
    "f",
    "f#",
    "g",
    "g#",
    "a",
    "a#",
    "b",
)
_PLAIN_DURATIONS: dict[int, str] = {1: "16", 2: "8", 4: "4", 8: "2", 16: "1"}
_DOTTED_DURATIONS: dict[int, str] = {3: "8", 6: "4", 12: "2"}
_DOTTED_FLAG = "{d}"


def to_alphatex(song: Song) -> str:
    """Return the alphaTex source for ``song``.

    The header holds the title, the artist, the rounded median tempo (informative only,
    sync uses the beat map) and the tuning as note names from string 1 to 6. Each measure
    is one line of beats; measures are separated by ``|``.
    """
    lines = [
        f'\\title "{_escape(song.meta.title)}"',
        f'\\artist "{_escape(song.meta.artist)}"',
        f"\\tempo {round(song.beat_map.tempo_bpm_median)}",
        "\\tuning " + " ".join(_tuning_names(song.tuning.midi)),
        ".",
    ]
    bars = [" ".join(_event_token(event) for event in measure.events) for measure in song.measures]
    if bars:
        lines.append(" |\n".join(bars))
    return "\n".join(lines) + "\n"


def _escape(text: str) -> str:
    """Make ``text`` safe inside an alphaTex double-quoted string.

    The text is normalised to NFC so diacritics have one canonical form, line breaks and
    runs of whitespace become single spaces, and backslashes and quotes are escaped.
    """
    flat = " ".join(unicodedata.normalize("NFC", text).split())
    return flat.replace("\\", "\\\\").replace('"', '\\"')


def _tuning_names(midi: tuple[int, ...]) -> list[str]:
    """Return alphaTex note names such as ``e4`` for each open-string MIDI pitch."""
    return [f"{_PITCH_CLASSES[pitch % 12]}{pitch // 12 - 1}" for pitch in midi]


def _event_token(event: Event) -> str:
    """Return the alphaTex token for one event: a rest, a single note or a chord."""
    duration = _duration_token(event.dur16)
    if not event.notes:
        return f"r.{duration}"
    if len(event.notes) == 1:
        note = event.notes[0]
        return f"{note.fret}.{note.string}.{duration}"
    pairs = " ".join(f"{note.fret}.{note.string}" for note in event.notes)
    return f"({pairs}).{duration}"


def _duration_token(dur16: int) -> str:
    """Return the alphaTex duration suffix for a length in sixteenths.

    Verified against alphaTab 1.9.0 (AlphaTexImporter, node): ``16``, ``8``, ``4``, ``2``,
    ``1`` parse as Sixteenth, Eighth, Quarter, Half, Whole; a dotted value is the base
    duration followed by the ``{d}`` beat effect (``8{d}``, ``4{d}``, ``2{d}`` give a
    dotted Eighth, Quarter, Half), also on rests and chords. Sharp tuning names such as
    ``f#3`` and ``\\title`` strings escaped with ``\\"`` and ``\\\\`` also round-trip. This is
    the only place that encodes durations.
    """
    if dur16 in _PLAIN_DURATIONS:
        return _PLAIN_DURATIONS[dur16]
    if dur16 in _DOTTED_DURATIONS:
        return f"{_DOTTED_DURATIONS[dur16]}{_DOTTED_FLAG}"
    raise ValueError(f"dur16 {dur16} has no alphaTex duration")
