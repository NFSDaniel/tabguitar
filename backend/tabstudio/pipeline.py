"""Run the TabStudio pipeline for one input file and report progress as JSON messages.

``run_pipeline`` executes the stages in order (decode, separate, transcribe_raw,
beats, build_song). The four expensive stages are cached with the rules of
``stages.py``: a stage is skipped only when its marker, its cache key and all of
its outputs match. ``build_song`` always runs, because it is cheap and depends on
the tuning and the title, which are not part of any cache key.

Each step is reported through ``emit`` as one JSON-compatible dict, following the
worker protocol of plan.md section 4.5. Failures are reported as an ``error``
message with a code from that protocol, and then raised as ``PipelineError``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from tabstudio import beats, paths, separation, transcription
from tabstudio.alphatex import to_alphatex
from tabstudio.audio_io import (
    CANONICAL_SR,
    AudioError,
    TooLongError,
    UnsupportedFormatError,
    decode_to_canonical,
    file_song_id,
    write_flac,
)
from tabstudio.bass_track import compute_bass_track
from tabstudio.beats import BeatSource, build_beat_grid, choose_beats, load_beats_raw
from tabstudio.cleanup import NoteGroup, clean_notes
from tabstudio.click import render_click
from tabstudio.fretboard import assign_positions
from tabstudio.guitar_presence import (
    GUITAR_STEM,
    MIX,
    OTHER_STEM,
    resolve_guitar_source,
    write_guitar_presence,
)
from tabstudio.models import ModelMissingError
from tabstudio.quantize import quantize
from tabstudio.song_model import (
    FORMAT_VERSION,
    TUNINGS,
    Audio,
    BeatMap,
    Song,
    SongMeta,
    Tuning,
    load_song,
    save_song,
    validate,
)
from tabstudio.stages import StageStore, stage_key
from tabstudio.transcription import GuitarSource, load_notes_raw, load_notes_raw_source

__all__ = [
    "CACHED_STAGES",
    "DEFAULT_STAGES",
    "STAGE_ORDER",
    "STAGE_OUTPUTS",
    "STAGE_WEIGHTS",
    "PipelineError",
    "PipelineOptions",
    "StageContext",
    "StageFn",
    "run_pipeline",
    "run_reprocess",
]

PIPELINE_VERSION = "0.1.0"

STAGE_ORDER: tuple[str, ...] = ("decode", "separate", "transcribe_raw", "beats", "build_song")
CACHED_STAGES: tuple[str, ...] = ("decode", "separate", "transcribe_raw", "beats")
STAGE_WEIGHTS: dict[str, float] = {
    "decode": 0.02,
    "separate": 0.70,
    "transcribe_raw": 0.15,
    "beats": 0.10,
    "build_song": 0.03,
}
STAGE_OUTPUTS: dict[str, tuple[str, ...]] = {
    "decode": ("audio/mix.flac", "input.json"),
    "separate": (
        "stems/guitar.flac",
        "stems/vocals.flac",
        "stems/bass.flac",
        "stems/drums.flac",
        "stems/rest.flac",
        "analysis/other.flac",
    ),
    "transcribe_raw": ("analysis/notes_raw.json",),
    "beats": ("analysis/beats.json",),
}

_DECODE_STAGE_VERSION = 1
_SEPARATE_STAGE_VERSION = 1
_MODEL_NAME = "htdemucs_6s"
_SHIFTS = 1
_OVERLAP = 0.25
_MIX_PATH = "audio/mix.flac"
_STEM_PATHS: tuple[tuple[str, str], ...] = (
    ("guitar", "stems/guitar.flac"),
    ("vocals", "stems/vocals.flac"),
    ("bass", "stems/bass.flac"),
    ("drums", "stems/drums.flac"),
    ("rest", "stems/rest.flac"),
    ("click", "stems/click.flac"),
)

_LOGGER = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], None]


class PipelineError(Exception):
    """A pipeline failure that has already been reported as an ``error`` message.

    Attributes:
        code: The error code from plan.md section 4.5.
        log_path: The worker log file, or None if no song folder existed yet.
    """

    def __init__(self, code: str, message: str, log_path: Path | None) -> None:
        """Store the code, the message and the log path."""
        super().__init__(message)
        self.code = code
        self.log_path = log_path


@dataclass(frozen=True)
class PipelineOptions:
    """User choices for one pipeline run.

    Attributes:
        tuning: Name of a tuning in ``song_model.TUNINGS``.
        guitar_source: ``"auto"``, ``"guitar"``, ``"guitar+other"``, ``"melodic"`` or ``"mix"`` for transcription.
        beat_source: ``"mix"`` or ``"drums"`` for beat tracking.
        title: Song title; defaults to the input file name without its suffix.
        artist: Artist name; empty by default.
        force: If True, every stage runs even when its cache is valid.

    Raises:
        ValueError: If ``tuning``, ``guitar_source`` or ``beat_source`` is unknown.
    """

    tuning: str = "standard"
    guitar_source: GuitarSource = "auto"
    beat_source: BeatSource = "mix"
    title: str | None = None
    artist: str = ""
    force: bool = False

    def __post_init__(self) -> None:
        """Reject unknown tuning and source names."""
        if self.tuning not in TUNINGS:
            raise ValueError(f"Unknown tuning: {self.tuning!r}")
        if self.guitar_source not in get_args(GuitarSource):
            raise ValueError(f"Unknown guitar source: {self.guitar_source!r}")
        if self.beat_source not in get_args(BeatSource):
            raise ValueError(f"Unknown beat source: {self.beat_source!r}")


@dataclass(frozen=True)
class StageContext:
    """Inputs given to every stage function.

    Attributes:
        input_path: The user's input file.
        song_dir: The song folder in the library.
        song_id: The 16-character song id.
        opts: The run options.
        report: Receives progress fractions in [0, 1] for the running stage.
    """

    input_path: Path
    song_dir: Path
    song_id: str
    opts: PipelineOptions
    report: Callable[[float], None]


StageFn = Callable[[StageContext], None]


def run_pipeline(
    input_path: Path | str,
    opts: PipelineOptions,
    emit: Emit,
    stages: Mapping[str, StageFn] | None = None,
) -> Song:
    """Run all stages for ``input_path`` and return the validated song.

    Messages go to ``emit`` in the order of plan.md section 4.5: a ``stage`` message
    with ``start``, then ``progress`` messages, then ``done`` or ``skipped``. The run
    ends with a ``done`` message. Logs go to ``logs/worker-<song_id>.log`` and to
    stderr.

    Args:
        input_path: The audio file to process.
        opts: The run options.
        emit: Receives each message as a dict.
        stages: Stage functions keyed by stage name. Defaults to the real stages;
            tests may inject replacements.

    Returns:
        The song as read back from ``song.json``.

    Raises:
        PipelineError: If any stage fails or the song is invalid. The ``error``
            message has already been emitted when this is raised.
    """
    stage_map: Mapping[str, StageFn] = DEFAULT_STAGES if stages is None else stages
    missing = [name for name in STAGE_ORDER if name not in stage_map]
    if missing:
        raise ValueError(f"Missing stage functions: {', '.join(missing)}")

    source = Path(input_path)
    if not source.is_file():
        raise _fail(emit, "input_not_found", f"Input file not found: {source}", None)

    return _run_pipeline_with_logging(
        source=source,
        song_id=None,  # will be computed from source
        opts=opts,
        emit=emit,
        stage_map=stage_map,
        skip_stages=frozenset(),
    )


def run_reprocess(
    song_id: str,
    opts: PipelineOptions,
    emit: Emit,
    stages: Mapping[str, StageFn] | None = None,
) -> Song:
    """Reprocess an already imported song with new options (tuning, guitar_source).

    This skips the decode stage entirely by reading the existing ``input.json`` and
    ``audio/mix.flac`` from the song directory. The cache keys for separate,
    transcribe_raw, and beats are computed from the existing song_id, so those
    stages are skipped when their outputs are already present and valid.

    Args:
        song_id: The 16-character song identifier.
        opts: The run options (tuning, guitar_source, beat_source, title, artist).
        emit: Receives each message as a dict.
        stages: Stage functions keyed by stage name. Defaults to the real stages;
            tests may inject replacements.

    Returns:
        The song as read back from ``song.json``.

    Raises:
        PipelineError: If the song directory is missing, inputs are invalid, or any
            stage fails. The ``error`` message has already been emitted when raised.
    """
    stage_map: Mapping[str, StageFn] = DEFAULT_STAGES if stages is None else stages
    missing = [name for name in STAGE_ORDER if name not in stage_map]
    if missing:
        raise ValueError(f"Missing stage functions: {', '.join(missing)}")

    song_dir = paths.song_dir(song_id)
    if not song_dir.is_dir():
        raise _fail(emit, "input_not_found", f"Song directory not found: {song_dir}", None)

    input_json = song_dir / "input.json"
    mix_flac = song_dir / "audio" / "mix.flac"
    if not input_json.is_file():
        raise _fail(emit, "input_not_found", f"Missing input.json for song {song_id}", None)
    if not mix_flac.is_file():
        raise _fail(emit, "input_not_found", f"Missing audio/mix.flac for song {song_id}", None)

    # Use the mix.flac as the source path for the stage context (stages don't read it).
    source = mix_flac
    return _run_pipeline_with_logging(
        source=source,
        song_id=song_id,
        opts=opts,
        emit=emit,
        stage_map=stage_map,
        skip_stages=frozenset(["decode"]),
    )


def _run_pipeline_with_logging(
    source: Path,
    song_id: str | None,
    opts: PipelineOptions,
    emit: Emit,
    stage_map: Mapping[str, StageFn],
    skip_stages: frozenset[str],
) -> Song:
    """Shared logging/error-handling wrapper for both run_pipeline and run_reprocess."""
    log_path: Path | None = None
    handlers: list[logging.Handler] = []
    previous_level = logging.NOTSET
    try:
        resolved_song_id = song_id if song_id is not None else file_song_id(source)
        log_path = paths.logs_dir() / f"worker-{resolved_song_id}.log"
        handlers, previous_level = _attach_logging(log_path)
        return _execute(source, resolved_song_id, opts, emit, stage_map, skip_stages)
    except PipelineError:
        raise
    except Exception as exc:
        code = _error_code(exc)
        _LOGGER.exception("Pipeline failed with code %s", code)
        raise _fail(emit, code, str(exc) or type(exc).__name__, log_path) from exc
    finally:
        if handlers:
            _detach_logging(handlers, previous_level)


def _execute(
    source: Path,
    song_id: str,
    opts: PipelineOptions,
    emit: Emit,
    stage_map: Mapping[str, StageFn],
    skip_stages: frozenset[str],
) -> Song:
    """Run the stages in order, honouring the cache, and return the validated song."""
    song_dir = paths.song_dir(song_id)
    song_dir.mkdir(parents=True, exist_ok=True)
    _LOGGER.info(
        "Pipeline start: song %s, input %s, tuning %s, force %s",
        song_id,
        source,
        opts.tuning,
        opts.force,
    )

    keys = _stage_keys(song_id, opts)
    store = StageStore(song_dir)
    completed = 0.0
    for name in STAGE_ORDER:
        # Handle explicitly skipped stages (e.g., decode for reprocess).
        if name in skip_stages:
            emit({"type": "stage", "stage": name, "state": "skipped"})
            _LOGGER.info("Stage %s skipped (reprocess uses existing mix.flac)", name)
            completed += STAGE_WEIGHTS[name]
            continue

        weight = STAGE_WEIGHTS[name]
        stage_opts = opts
        key = keys.get(name)
        if (
            name == "transcribe_raw"
            and opts.guitar_source == "auto"
            and _has_presence_stems(song_dir)
        ):
            resolved = resolve_guitar_source(song_dir)
            stage_opts = replace(opts, guitar_source=resolved)
            key = _transcribe_stage_key(keys["separate"], resolved)
        if key is not None and not opts.force and store.is_done(name, key):
            emit({"type": "stage", "stage": name, "state": "skipped"})
            _LOGGER.info("Stage %s skipped, cache is valid", name)
            completed += weight
            continue

        if key is not None:
            store.invalidate(name)
        emit({"type": "stage", "stage": name, "state": "start"})
        _LOGGER.info("Stage %s started", name)
        context = StageContext(
            input_path=source,
            song_dir=song_dir,
            song_id=song_id,
            opts=stage_opts,
            report=_make_reporter(emit, name, completed, weight),
        )
        started = time.perf_counter()
        stage_map[name](context)
        if key is not None:
            store.mark_done(name, key, STAGE_OUTPUTS[name])
        seconds = round(time.perf_counter() - started, 1)
        emit({"type": "stage", "stage": name, "state": "done", "seconds": seconds})
        _LOGGER.info("Stage %s done in %.1f s", name, seconds)
        completed += weight

    song = load_song(song_dir / "song.json")
    problems = validate(song)
    if problems:
        raise ValueError("song.json failed validation: " + "; ".join(problems))
    emit({"type": "done", "song_id": song_id})
    _LOGGER.info("Pipeline done: song %s", song_id)
    return song


def _has_presence_stems(song_dir: Path) -> bool:
    """Return True when the stems needed to resolve ``"auto"`` guitar source exist."""
    return (
        (song_dir / GUITAR_STEM).is_file()
        and (song_dir / OTHER_STEM).is_file()
        and (song_dir / MIX).is_file()
    )


def _transcribe_stage_key(separate_key: str, guitar_source: GuitarSource) -> str:
    """Return the cache key for ``transcribe_raw`` with a concrete or requested source."""
    return stage_key(
        "transcribe_raw",
        transcription.STAGE_VERSION,
        {
            "guitar_source": guitar_source,
            "onset_threshold": transcription.ONSET_THRESHOLD,
            "frame_threshold": transcription.FRAME_THRESHOLD,
            "min_note_length_ms": transcription.MIN_NOTE_LENGTH_MS,
        },
        [separate_key],
    )


def _stage_keys(song_id: str, opts: PipelineOptions) -> dict[str, str]:
    """Return the cache key of every cached stage, computed from its upstream keys."""
    decode_key = stage_key("decode", _DECODE_STAGE_VERSION, {"source_sha256": song_id}, [])
    separate_key = stage_key(
        "separate",
        _SEPARATE_STAGE_VERSION,
        {"model": _MODEL_NAME, "shifts": _SHIFTS, "overlap": _OVERLAP},
        [decode_key],
    )
    transcribe_key = _transcribe_stage_key(separate_key, opts.guitar_source)
    beat_upstream = decode_key if opts.beat_source == "mix" else separate_key
    beats_key = stage_key(
        "beats",
        beats.STAGE_VERSION,
        {"beat_source": opts.beat_source},
        [beat_upstream],
    )
    return {
        "decode": decode_key,
        "separate": separate_key,
        "transcribe_raw": transcribe_key,
        "beats": beats_key,
    }


def _make_reporter(
    emit: Emit, stage: str, completed: float, weight: float
) -> Callable[[float], None]:
    """Return a progress callback that emits ``progress`` messages for one stage."""

    def report(fraction: float) -> None:
        emit(
            {
                "type": "progress",
                "stage": stage,
                "fraction": fraction,
                "overall": completed + weight * fraction,
            }
        )

    return report


def _fail(emit: Emit, code: str, message: str, log_path: Path | None) -> PipelineError:
    """Emit an ``error`` message and return the exception to raise."""
    emit(
        {
            "type": "error",
            "code": code,
            "message": message,
            "log": None if log_path is None else str(log_path),
        }
    )
    return PipelineError(code, message, log_path)


def _error_code(exc: BaseException) -> str:
    """Map an exception raised by a stage to an error code from plan.md section 4.5."""
    if isinstance(exc, UnsupportedFormatError):
        return "unsupported_format"
    if isinstance(exc, TooLongError):
        return "too_long"
    if isinstance(exc, AudioError):
        return "decode_failed"
    if isinstance(exc, ModelMissingError):
        return "model_missing"
    if isinstance(exc, MemoryError) or _looks_like_out_of_memory(exc):
        return "out_of_memory"
    return "internal"


def _looks_like_out_of_memory(exc: BaseException) -> bool:
    """Return True for PyTorch allocation failures, which are plain RuntimeErrors."""
    text = str(exc).lower()
    return (
        type(exc).__name__ == "OutOfMemoryError"
        or "out of memory" in text
        or "can't allocate memory" in text
    )


def _attach_logging(log_path: Path) -> tuple[list[logging.Handler], int]:
    """Send the ``tabstudio`` logs to the worker log file and to stderr.

    Returns the handlers and the previous level of the logger, for ``_detach_logging``.
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers: list[logging.Handler] = [
        logging.FileHandler(log_path, encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ]
    logger = logging.getLogger("tabstudio")
    previous_level = logger.level
    for handler in handlers:
        handler.setFormatter(formatter)
        handler.setLevel(logging.INFO)
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return handlers, previous_level


def _detach_logging(handlers: list[logging.Handler], previous_level: int) -> None:
    """Remove and close the handlers added by ``_attach_logging`` and restore the level."""
    logger = logging.getLogger("tabstudio")
    for handler in handlers:
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(previous_level)


def _utc_now() -> str:
    """Return the current UTC time as an ISO 8601 string with a Z suffix."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    """Return the full SHA-256 hex digest of a file, read in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _decode_stage(ctx: StageContext) -> None:
    """Decode the input to the canonical mix and write ``input.json``."""
    (ctx.song_dir / "audio").mkdir(parents=True, exist_ok=True)
    info = decode_to_canonical(ctx.input_path, ctx.song_dir / _MIX_PATH)
    StageStore(ctx.song_dir).atomic_write_json(
        ctx.song_dir / "input.json",
        {
            "source_filename": ctx.input_path.name,
            "source_sha256": _sha256_file(ctx.input_path),
            "duration_sec": info.duration_sec,
            "imported_at": _utc_now(),
        },
    )


def _separate_stage(ctx: StageContext) -> None:
    """Separate the canonical mix into stems."""
    separation.separate(
        ctx.song_dir / _MIX_PATH,
        ctx.song_dir,
        progress=ctx.report,
        shifts=_SHIFTS,
        overlap=_OVERLAP,
    )


def _transcribe_stage(ctx: StageContext) -> None:
    """Transcribe the guitar stem into raw notes."""
    transcription.transcribe_raw(
        ctx.song_dir,
        guitar_source=ctx.opts.guitar_source,
        progress=ctx.report,
    )


def _beats_stage(ctx: StageContext) -> None:
    """Track the beats of the mix or the drum stem."""
    beats.detect_beats(ctx.song_dir, source=ctx.opts.beat_source)


def _chord_change_times(groups: Sequence[NoteGroup]) -> tuple[float, ...]:
    """Return the group onsets where the set of sounding pitch classes changes."""
    changes: list[float] = []
    previous: frozenset[int] | None = None
    for group in groups:
        current = frozenset(note.midi % 12 for note in group.notes)
        if not current:
            continue
        if previous is not None and current != previous:
            changes.append(float(group.t))
        previous = current
    return tuple(changes)


def _build_song_stage(ctx: StageContext) -> None:
    """Build ``song.json``, ``song.alphatex``, the click track and the guitar-presence check."""
    song_dir = ctx.song_dir
    info = json.loads((song_dir / "input.json").read_text(encoding="utf-8"))
    duration = float(info["duration_sec"])
    tuning = Tuning(name=ctx.opts.tuning, midi=TUNINGS[ctx.opts.tuning])
    bass = compute_bass_track(song_dir)
    groups = clean_notes(load_notes_raw(song_dir), tuning, bass=bass)
    raw_beats = load_beats_raw(song_dir)
    onsets = [group.t for group in groups]
    chord_changes = _chord_change_times(groups)
    choice = choose_beats(raw_beats, duration, onsets, chord_changes)
    if choice.source == "constant":
        _LOGGER.info("Beat grid from the constant-tempo fallback after scoring the candidates")
    elif choice.source == "onset":
        _LOGGER.info(
            "Beat grid from the onset autocorrelation, factor %s, after scoring the candidates",
            choice.factor,
        )
    elif choice.source == "scaled":
        _LOGGER.info(
            "Beat grid rescaled by %s after scoring against the note onsets and chord changes",
            choice.factor,
        )
    grid = build_beat_grid(choice.raw, duration)
    measures = assign_positions(quantize(groups, grid), tuning, bass=bass)
    beat_map = BeatMap(tempo_bpm_median=grid.tempo_bpm_median, beats=grid.beats)
    title = ctx.opts.title if ctx.opts.title is not None else ctx.input_path.stem
    song = Song(
        format_version=FORMAT_VERSION,
        pipeline_version=PIPELINE_VERSION,
        song_id=ctx.song_id,
        meta=SongMeta(
            title=title,
            artist=ctx.opts.artist,
            duration_sec=duration,
            source_filename=ctx.input_path.name,
            created_at=_utc_now(),
        ),
        tuning=tuning,
        audio=Audio(sample_rate=CANONICAL_SR, stems=_STEM_PATHS),
        time_signature=(grid.beats_per_bar, 4),
        beat_map=beat_map,
        measures=tuple(measures),
    )
    write_flac(
        song_dir / "stems" / "click.flac",
        render_click(beat_map, duration, CANONICAL_SR),
        CANONICAL_SR,
    )
    StageStore(song_dir).atomic_write_bytes(
        song_dir / "song.alphatex", to_alphatex(song).encode("utf-8")
    )
    source_used = load_notes_raw_source(song_dir) or (
        ctx.opts.guitar_source if ctx.opts.guitar_source != "auto" else "guitar"
    )
    write_guitar_presence(song_dir, source_used=source_used)
    # song.json is written last, so its presence means the other outputs are complete.
    save_song(song, song_dir / "song.json")


DEFAULT_STAGES: Mapping[str, StageFn] = {
    "decode": _decode_stage,
    "separate": _separate_stage,
    "transcribe_raw": _transcribe_stage,
    "beats": _beats_stage,
    "build_song": _build_song_stage,
}
