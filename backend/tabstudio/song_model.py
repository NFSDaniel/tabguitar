"""Song data model for TabStudio.

Frozen dataclasses describe a song. ``to_dict`` and ``from_dict`` convert between
the dataclasses and the song.json v1 layout, ``save_song`` and ``load_song``
persist it atomically, and ``validate`` checks the format invariants.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FORMAT_VERSION = 1
STRING_COUNT = 6
MAX_FRET = 24

TUNINGS: dict[str, tuple[int, ...]] = {
    "standard": (64, 59, 55, 50, 45, 40),
    "eb": (63, 58, 54, 49, 44, 39),
    "dropd": (64, 59, 55, 50, 45, 38),
}
ALLOWED_DUR16 = frozenset({1, 2, 3, 4, 6, 8, 12, 16})
TIME_SIGNATURES: tuple[tuple[int, int], ...] = ((4, 4), (3, 4))


class SongFormatError(ValueError):
    """Raised when a song document does not have the expected structure."""


class UnsupportedFormatVersionError(SongFormatError):
    """Raised when a song document uses a format_version this code cannot read."""


@dataclass(frozen=True)
class Tuning:
    """Guitar tuning; ``midi[i]`` is the open-string pitch of string ``i + 1``."""

    name: str
    midi: tuple[int, ...]


@dataclass(frozen=True)
class Audio:
    """Audio settings and the stem files, as ``(stem name, relative path)`` pairs."""

    sample_rate: int
    stems: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SongMeta:
    """Descriptive metadata about the song."""

    title: str
    artist: str
    duration_sec: float
    source_filename: str
    created_at: str


@dataclass(frozen=True)
class Beat:
    """A single quarter-note beat at time ``t`` seconds."""

    t: float
    downbeat: bool
    extrapolated: bool


@dataclass(frozen=True)
class BeatMap:
    """Tempo and the ordered list of beats."""

    tempo_bpm_median: float
    beats: tuple[Beat, ...]


@dataclass(frozen=True)
class Note:
    """A fretted note on one string of an event."""

    string: int
    fret: int
    midi: int
    t_onset: float
    confidence: float
    palm_mute: bool


@dataclass(frozen=True)
class Event:
    """A sounding slot inside a measure; an event without notes is a rest."""

    pos16: int
    dur16: int
    chord_name: str | None
    notes: tuple[Note, ...]


@dataclass(frozen=True)
class Measure:
    """One bar of the piece, starting at ``start_beat`` in the beat map."""

    index: int
    start_beat: int
    events: tuple[Event, ...]


@dataclass(frozen=True)
class Song:
    """A complete song as stored in song.json."""

    format_version: int
    pipeline_version: str
    song_id: str
    meta: SongMeta
    tuning: Tuning
    audio: Audio
    time_signature: tuple[int, int]
    beat_map: BeatMap
    measures: tuple[Measure, ...]


def to_dict(song: Song) -> dict[str, Any]:
    """Convert a song to a JSON-compatible dict in the song.json v1 layout."""
    return {
        "format_version": song.format_version,
        "pipeline_version": song.pipeline_version,
        "song_id": song.song_id,
        "meta": {
            "title": song.meta.title,
            "artist": song.meta.artist,
            "duration_sec": song.meta.duration_sec,
            "source_filename": song.meta.source_filename,
            "created_at": song.meta.created_at,
        },
        "tuning": {"name": song.tuning.name, "midi": list(song.tuning.midi)},
        "audio": {
            "sample_rate": song.audio.sample_rate,
            "stems": {name: path for name, path in song.audio.stems},
        },
        "time_signature": list(song.time_signature),
        "beat_map": {
            "tempo_bpm_median": song.beat_map.tempo_bpm_median,
            "beats": [
                {"t": beat.t, "downbeat": beat.downbeat, "extrapolated": beat.extrapolated}
                for beat in song.beat_map.beats
            ],
        },
        "measures": [
            {
                "index": measure.index,
                "start_beat": measure.start_beat,
                "events": [_event_to_dict(event) for event in measure.events],
            }
            for measure in song.measures
        ],
    }


def _event_to_dict(event: Event) -> dict[str, Any]:
    return {
        "pos16": event.pos16,
        "dur16": event.dur16,
        "chord_name": event.chord_name,
        "notes": [
            {
                "string": note.string,
                "fret": note.fret,
                "midi": note.midi,
                "t_onset": note.t_onset,
                "confidence": note.confidence,
                "palm_mute": note.palm_mute,
            }
            for note in event.notes
        ],
    }


def from_dict(data: dict[str, Any]) -> Song:
    """Build a Song from a dict in the song.json layout.

    Raises UnsupportedFormatVersionError for a newer format and SongFormatError
    for missing or malformed keys. Semantic checks are left to ``validate``.
    """
    if not isinstance(data, dict):
        raise SongFormatError("song document must be a JSON object")
    version = _require(data, "format_version", "song")
    if not isinstance(version, int) or isinstance(version, bool):
        raise SongFormatError("format_version must be an integer")
    if version > FORMAT_VERSION:
        raise UnsupportedFormatVersionError(
            f"format_version {version} is newer than the supported version {FORMAT_VERSION}"
        )
    if version != FORMAT_VERSION:
        raise SongFormatError(f"unsupported format_version {version}")

    meta = _obj(data, "meta", "song")
    tuning = _obj(data, "tuning", "song")
    audio = _obj(data, "audio", "song")
    beat_map = _obj(data, "beat_map", "song")
    stems = _obj(audio, "stems", "audio")
    return Song(
        format_version=version,
        pipeline_version=_require(data, "pipeline_version", "song"),
        song_id=_require(data, "song_id", "song"),
        meta=SongMeta(
            title=_require(meta, "title", "meta"),
            artist=_require(meta, "artist", "meta"),
            duration_sec=_require(meta, "duration_sec", "meta"),
            source_filename=_require(meta, "source_filename", "meta"),
            created_at=_require(meta, "created_at", "meta"),
        ),
        tuning=Tuning(
            name=_require(tuning, "name", "tuning"),
            midi=tuple(_list(tuning, "midi", "tuning")),
        ),
        audio=Audio(
            sample_rate=_require(audio, "sample_rate", "audio"),
            stems=tuple((name, path) for name, path in stems.items()),
        ),
        time_signature=tuple(_list(data, "time_signature", "song")),
        beat_map=BeatMap(
            tempo_bpm_median=_require(beat_map, "tempo_bpm_median", "beat_map"),
            beats=tuple(_beat_from(item) for item in _list(beat_map, "beats", "beat_map")),
        ),
        measures=tuple(_measure_from(item) for item in _list(data, "measures", "song")),
    )


def _beat_from(item: Any) -> Beat:
    beat = _as_obj(item, "beat")
    return Beat(
        t=_require(beat, "t", "beat"),
        downbeat=_require(beat, "downbeat", "beat"),
        extrapolated=_require(beat, "extrapolated", "beat"),
    )


def _measure_from(item: Any) -> Measure:
    measure = _as_obj(item, "measure")
    return Measure(
        index=_require(measure, "index", "measure"),
        start_beat=_require(measure, "start_beat", "measure"),
        events=tuple(_event_from(e) for e in _list(measure, "events", "measure")),
    )


def _event_from(item: Any) -> Event:
    event = _as_obj(item, "event")
    chord_name = _require(event, "chord_name", "event")
    return Event(
        pos16=_require(event, "pos16", "event"),
        dur16=_require(event, "dur16", "event"),
        chord_name=chord_name,
        notes=tuple(_note_from(n) for n in _list(event, "notes", "event")),
    )


def _note_from(item: Any) -> Note:
    note = _as_obj(item, "note")
    return Note(
        string=_require(note, "string", "note"),
        fret=_require(note, "fret", "note"),
        midi=_require(note, "midi", "note"),
        t_onset=_require(note, "t_onset", "note"),
        confidence=_require(note, "confidence", "note"),
        palm_mute=_require(note, "palm_mute", "note"),
    )


def _require(mapping: dict[str, Any], key: str, where: str) -> Any:
    if key not in mapping:
        raise SongFormatError(f"missing key '{key}' in {where}")
    return mapping[key]


def _as_obj(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SongFormatError(f"{where} must be a JSON object")
    return value


def _obj(mapping: dict[str, Any], key: str, where: str) -> dict[str, Any]:
    return _as_obj(_require(mapping, key, where), f"'{key}' in {where}")


def _list(mapping: dict[str, Any], key: str, where: str) -> list[Any]:
    value = _require(mapping, key, where)
    if not isinstance(value, list):
        raise SongFormatError(f"'{key}' in {where} must be a list")
    return value


def save_song(song: Song, path: Path | str) -> None:
    """Write the song to ``path`` as UTF-8 JSON, replacing the file atomically."""
    target = Path(path)
    text = json.dumps(to_dict(song), indent=2, ensure_ascii=False) + "\n"
    tmp = target.with_name(target.name + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def load_song(path: Path | str) -> Song:
    """Read and parse a song.json file; see ``from_dict`` for the errors raised."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return from_dict(data)


def validate(song: Song) -> list[str]:
    """Return human-readable invariant violations; an empty list means the song is valid."""
    problems: list[str] = []
    problems += _check_tuning(song)
    time_signature_problems = _check_time_signature(song)
    problems += time_signature_problems
    problems += _check_beats(song)
    if time_signature_problems:
        # Measure and event checks need beats per bar, which is unknown here.
        return problems

    beats_per_bar = song.time_signature[0]
    bar16 = beats_per_bar * 4
    beat_count = len(song.beat_map.beats)
    for k, measure in enumerate(song.measures):
        where = f"measures[{k}]"
        if measure.index != k:
            problems.append(f"{where}.index is {measure.index}, expected {k}")
        expected_start = k * beats_per_bar
        if measure.start_beat != expected_start:
            problems.append(
                f"{where}.start_beat is {measure.start_beat}, expected {expected_start}"
            )
        if measure.start_beat + beats_per_bar > beat_count:
            problems.append(
                f"{where} needs beats up to index {measure.start_beat + beats_per_bar - 1}, "
                f"but beat_map has only {beat_count} beats"
            )
        problems += _check_events(where, measure, bar16, song.tuning.midi)
    return problems


def _check_tuning(song: Song) -> list[str]:
    problems: list[str] = []
    midi = song.tuning.midi
    if len(midi) != STRING_COUNT:
        problems.append(f"tuning.midi must have {STRING_COUNT} entries, got {len(midi)}")
    expected = TUNINGS.get(song.tuning.name)
    if expected is not None and midi != expected:
        problems.append(
            f"tuning '{song.tuning.name}' does not match TUNINGS: expected {list(expected)}, "
            f"got {list(midi)}"
        )
    return problems


def _check_time_signature(song: Song) -> list[str]:
    if tuple(song.time_signature) not in TIME_SIGNATURES:
        return [f"time_signature must be [4, 4] or [3, 4], got {list(song.time_signature)}"]
    return []


def _check_beats(song: Song) -> list[str]:
    problems: list[str] = []
    beats = song.beat_map.beats
    duration = song.meta.duration_sec
    for i, beat in enumerate(beats):
        if i > 0 and beat.t <= beats[i - 1].t:
            problems.append(
                f"beat_map.beats[{i}] (t={beat.t}) is not strictly after "
                f"beats[{i - 1}] (t={beats[i - 1].t})"
            )
        if not beat.extrapolated and not 0 <= beat.t <= duration:
            problems.append(
                f"beat_map.beats[{i}] is not extrapolated but t={beat.t} is outside [0, {duration}]"
            )
    return problems


def _check_events(where: str, measure: Measure, bar16: int, midi: tuple[int, ...]) -> list[str]:
    problems: list[str] = []
    cursor = 0
    previous_pos: int | None = None
    total = 0
    for j, event in enumerate(measure.events):
        loc = f"{where}.events[{j}] (pos16={event.pos16})"
        if previous_pos is not None and event.pos16 < previous_pos:
            problems.append(f"{loc} is not sorted by pos16")
        elif event.pos16 < cursor:
            problems.append(f"{loc} overlaps the previous event")
        elif event.pos16 > cursor:
            problems.append(f"{loc} leaves a gap of {event.pos16 - cursor} sixteenths")
        if event.dur16 not in ALLOWED_DUR16:
            problems.append(f"{loc} has dur16 {event.dur16}, which is not allowed")
        if event.pos16 + event.dur16 > bar16:
            problems.append(
                f"{loc} extends past the bar end ({event.pos16 + event.dur16} > {bar16} sixteenths)"
            )
        cursor = event.pos16 + event.dur16
        previous_pos = event.pos16
        total += event.dur16
        problems += _check_notes(loc, event, midi)
    if total != bar16:
        problems.append(f"{where} dur16 values sum to {total}, expected {bar16}")
    return problems


def _check_notes(loc: str, event: Event, midi: tuple[int, ...]) -> list[str]:
    problems: list[str] = []
    seen: set[int] = set()
    for note in event.notes:
        if note.string in seen:
            problems.append(f"{loc} has duplicate string {note.string}")
        seen.add(note.string)
        if not 1 <= note.string <= STRING_COUNT:
            problems.append(f"{loc} has string {note.string}, which is outside 1..{STRING_COUNT}")
        elif len(midi) == STRING_COUNT:
            expected = midi[note.string - 1] + note.fret
            if note.midi != expected:
                problems.append(
                    f"{loc} note on string {note.string} has midi {note.midi}, "
                    f"expected {expected} (open string + fret {note.fret})"
                )
        if not 0 <= note.fret <= MAX_FRET:
            problems.append(
                f"{loc} note on string {note.string} has fret {note.fret}, "
                f"which is outside 0..{MAX_FRET}"
            )
        if note.palm_mute:
            problems.append(
                f"{loc} note on string {note.string} sets palm_mute, which must be False"
            )
    return problems
