"""Note transcription of the guitar stem with the offline Basic Pitch ONNX model.

``transcribe_raw`` builds a mono signal from the guitar stem (optionally summed
with the ``other`` analysis stem), writes it to a temporary WAV inside the song
folder, runs Basic Pitch on it and stores the raw note events in
``analysis/notes_raw.json``. Basic Pitch is imported inside the function so that
importing this module stays cheap. Only the ONNX model is used, so TensorFlow is
never imported.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

import numpy as np
import soundfile as sf

from tabstudio.audio_io import read_audio
from tabstudio.guitar_presence import ConcreteGuitarSource, resolve_guitar_source
from tabstudio.models import basic_pitch_model_path
from tabstudio.stages import StageStore

GuitarSource = Literal["auto", "guitar", "guitar+other", "melodic", "mix"]

# Tuned on the GuitarSet train half (plan step 45): a higher onset threshold removes the
# low-confidence false positives of real-guitar recordings; a slightly higher frame threshold
# drops the weak notes whose pitch confidence never settles, which left more octave and melody
# notes intact than the old cleanup had to delete.
ONSET_THRESHOLD = 0.5
FRAME_THRESHOLD = 0.22
MIN_NOTE_LENGTH_MS = 50.0
NOTES_RAW_FORMAT_VERSION = 1
# v5: chunked transcription with context window, ownership by onset, end extension from next chunk.
STAGE_VERSION = 5

# Chunking parameters for progress reporting during transcription.
CHUNK_DURATION_S = 20.0
CHUNK_OVERLAP_S = 1.0
# Maximum onset difference to match a note end extension from the next chunk.
END_MATCH_WINDOW_S = 0.05

_GUITAR_SOURCES: tuple[str, ...] = get_args(GuitarSource)
_CONCRETE_SOURCES: tuple[str, ...] = get_args(ConcreteGuitarSource)
_GUITAR_STEM = Path("stems") / "guitar.flac"
_OTHER_STEM = Path("analysis") / "other.flac"
_REST_STEM = Path("stems") / "rest.flac"
_VOCALS_STEM = Path("stems") / "vocals.flac"
_MIX = Path("audio") / "mix.flac"
_NOTES_RAW = Path("analysis") / "notes_raw.json"
_TEMP_WAV = "transcribe_tmp.wav"


@dataclass(frozen=True)
class RawNote:
    """One transcribed note: times in seconds, MIDI pitch and amplitude in [0, 1]."""

    start: float
    end: float
    midi: int
    amplitude: float


def transcribe_raw(
    song_dir: Path,
    *,
    guitar_source: GuitarSource,
    onset_threshold: float = ONSET_THRESHOLD,
    frame_threshold: float = FRAME_THRESHOLD,
    progress: Callable[[float], None] | None = None,
) -> list[RawNote]:
    """Transcribe the chosen stem mix of ``song_dir`` and store the raw notes as JSON.

    With ``"auto"`` the source is chosen via ``resolve_guitar_source``; ``"guitar+other"``
    adds ``analysis/other.flac`` and ``"melodic"`` adds ``stems/rest.flac`` and
    ``stems/vocals.flac``; ``"mix"`` transcribes the full ``audio/mix.flac``. The resolved source is recorded in ``analysis/notes_raw.json``.
    ``onset_threshold`` and ``frame_threshold`` are forwarded to Basic Pitch; the defaults are
    the module constants that the pipeline caches on.
    The audio is processed in chunks (``CHUNK_DURATION_S`` seconds with ``CHUNK_OVERLAP_S``
    seconds context on each side) so that progress can be reported. Each chunk runs inference
    on an extended window with context on both sides. Notes are assigned to the chunk that
    owns their onset: a note belongs to chunk ``k`` if its onset falls in
    ``[chunk_start, chunk_end - CHUNK_OVERLAP_S)`` (or the last chunk, which owns all remaining).
    If a note's end is truncated by the chunk window, it is extended using the matching note
    (same MIDI pitch, onset within ``END_MATCH_WINDOW_S``) from the next chunk's detection.
    If ``progress`` is provided, it is called after each chunk with the fraction ``0..1`` done;
    a single-chunk file still calls it once with ``1.0``.
    The notes are sorted by (start, midi, end), written atomically to
    ``analysis/notes_raw.json`` and returned. Temporary WAV files are removed on success
    and on failure.

    Raises:
        ValueError: If ``guitar_source`` is unknown, a threshold is outside ``[0, 1]`` or
            the stems differ in sample rate.
        FileNotFoundError: If a required stem file is missing.
        ModelMissingError: If the Basic Pitch model file is not available offline.
    """
    if guitar_source not in _GUITAR_SOURCES:
        raise ValueError(f"guitar_source must be one of {_GUITAR_SOURCES}, got {guitar_source!r}")
    for name, value in (("onset_threshold", onset_threshold), ("frame_threshold", frame_threshold)):
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be in [0, 1], got {value!r}")
    song = Path(song_dir)
    resolved_source: ConcreteGuitarSource = (
        resolve_guitar_source(song) if guitar_source == "auto" else guitar_source
    )
    mono, sample_rate = _load_mono_mix(song, resolved_source)
    model_path = basic_pitch_model_path()

    from basic_pitch import inference

    total_samples = mono.shape[0]
    chunk_samples = int(CHUNK_DURATION_S * sample_rate)
    overlap_samples = int(CHUNK_OVERLAP_S * sample_rate)
    step_samples = chunk_samples - overlap_samples

    if step_samples <= 0:
        raise ValueError("CHUNK_OVERLAP_S must be less than CHUNK_DURATION_S")

    # Calculate chunk start positions (these define the "ownership" intervals)
    chunk_starts: list[int] = []
    pos = 0
    while pos < total_samples:
        chunk_starts.append(pos)
        pos += step_samples

    n_chunks = len(chunk_starts)

    def _report(fraction: float) -> None:
        if progress is not None:
            progress(fraction)

    # For files with only one chunk, just run once and report 1.0
    if n_chunks == 1:
        try:
            wav_path = song / _TEMP_WAV
            try:
                sf.write(str(wav_path), mono, sample_rate, subtype="FLOAT", format="WAV")
                _, _, note_events = inference.predict(
                    wav_path,
                    model_path,
                    onset_threshold=onset_threshold,
                    frame_threshold=frame_threshold,
                    minimum_note_length=MIN_NOTE_LENGTH_MS,
                    melodia_trick=True,
                )
            finally:
                wav_path.unlink(missing_ok=True)

            notes = sorted(
                (_to_raw_note(event) for event in note_events),
                key=lambda note: (note.start, note.midi, note.end),
            )
            _report(1.0)
            payload = {
                "format_version": NOTES_RAW_FORMAT_VERSION,
                "guitar_source": resolved_source,
                "onset_threshold": onset_threshold,
                "frame_threshold": frame_threshold,
                "min_note_length_ms": MIN_NOTE_LENGTH_MS,
                "notes": [
                    {
                        "start": note.start,
                        "end": note.end,
                        "midi": note.midi,
                        "amplitude": note.amplitude,
                    }
                    for note in notes
                ],
            }
            StageStore(song).atomic_write_json(song / _NOTES_RAW, payload)
            return notes
        finally:
            for temp_file in song.glob(f"{_TEMP_WAV}*"):
                temp_file.unlink(missing_ok=True)

    # Multi-chunk case: compute chunk ownership intervals
    # chunk k owns onsets in [start_k, end_k - overlap) for k < n-1, last owns [start_n, total_duration]
    chunk_ownership: list[tuple[float, float]] = []  # (ownership_start, ownership_end)
    for i, start_sample in enumerate(chunk_starts):
        start_time = start_sample / sample_rate
        if i < n_chunks - 1:
            # Non-last chunk: owns up to end - overlap
            end_sample = min(start_sample + chunk_samples, total_samples)
            end_time = end_sample / sample_rate
            ownership_end = end_time - CHUNK_OVERLAP_S
        else:
            # Last chunk: owns everything to the end
            ownership_end = total_samples / sample_rate
        chunk_ownership.append((start_time, ownership_end))

    # Run inference on each chunk with extended context window
    # chunk k infers on [start_k - overlap, end_k + overlap] clipped to file
    chunk_notes_by_chunk: list[list[RawNote]] = []
    try:
        for i, start_sample in enumerate(chunk_starts):
            # Compute inference window with context
            infer_start_sample = max(0, start_sample - overlap_samples)
            end_sample = min(start_sample + chunk_samples, total_samples)
            infer_end_sample = min(total_samples, end_sample + overlap_samples)

            chunk_mono = mono[infer_start_sample:infer_end_sample]
            infer_start_time = infer_start_sample / sample_rate

            if chunk_mono.size == 0:
                chunk_notes_by_chunk.append([])
                _report((i + 1) / n_chunks)
                continue

            wav_path = song / f"{_TEMP_WAV}.{i}"
            try:
                sf.write(str(wav_path), chunk_mono, sample_rate, subtype="FLOAT", format="WAV")
                _, _, note_events = inference.predict(
                    wav_path,
                    model_path,
                    onset_threshold=onset_threshold,
                    frame_threshold=frame_threshold,
                    minimum_note_length=MIN_NOTE_LENGTH_MS,
                    melodia_trick=True,
                )
            finally:
                wav_path.unlink(missing_ok=True)

            # Convert to absolute times
            chunk_notes = [
                RawNote(
                    start=event[0] + infer_start_time,
                    end=event[1] + infer_start_time,
                    midi=int(event[2]),
                    amplitude=float(event[3]),
                )
                for event in note_events
            ]
            chunk_notes_by_chunk.append(chunk_notes)
            _report((i + 1) / n_chunks)
    finally:
        for temp_file in song.glob(f"{_TEMP_WAV}*"):
            temp_file.unlink(missing_ok=True)

    # Assign notes to owning chunks: each chunk k keeps only notes whose onset
    # falls in its ownership interval [ownership_start_k, ownership_end_k).
    # Notes from chunk k's inference with onsets outside its ownership are discarded
    # (they belong to the chunk that owns that onset time).
    owned_notes: list[list[RawNote]] = [[] for _ in range(n_chunks)]
    for i, notes in enumerate(chunk_notes_by_chunk):
        own_start, own_end = chunk_ownership[i]
        for note in notes:
            if own_start <= note.start < own_end:
                owned_notes[i].append(note)
            # Notes with onset outside this chunk's ownership are ignored
            # (they will be/are picked up by the chunk that owns their onset)

    # Extend note ends using next chunk's detections
    # For each chunk except last, check if any owned notes have end > ownership_end (truncated)
    # If so, look in next chunk for same MIDI pitch with onset within END_MATCH_WINDOW_S
    # and take the longer end
    for k in range(n_chunks - 1):
        ownership_end = chunk_ownership[k][1]
        next_chunk_notes = owned_notes[k + 1]
        # Build a lookup for next chunk notes by MIDI pitch
        next_by_midi: dict[int, list[RawNote]] = {}
        for note in next_chunk_notes:
            next_by_midi.setdefault(note.midi, []).append(note)

        for note in owned_notes[k]:
            if note.end > ownership_end + END_MATCH_WINDOW_S and note.midi in next_by_midi:
                # This note's end was truncated by the inference window
                # Look for matching note in next chunk
                for next_note in next_by_midi[note.midi]:
                    if abs(next_note.start - note.start) <= END_MATCH_WINDOW_S:
                        # Found matching note - extend end
                        note.end = max(note.end, next_note.end)
                        break

    # Collect all owned notes (no deduplication needed - ownership is exclusive)
    all_notes = []
    for notes in owned_notes:
        all_notes.extend(notes)

    notes = sorted(
        all_notes,
        key=lambda note: (note.start, note.midi, note.end),
    )
    payload = {
        "format_version": NOTES_RAW_FORMAT_VERSION,
        "guitar_source": resolved_source,
        "onset_threshold": onset_threshold,
        "frame_threshold": frame_threshold,
        "min_note_length_ms": MIN_NOTE_LENGTH_MS,
        "notes": [
            {"start": note.start, "end": note.end, "midi": note.midi, "amplitude": note.amplitude}
            for note in notes
        ],
    }
    StageStore(song).atomic_write_json(song / _NOTES_RAW, payload)
    return notes


def load_notes_raw(song_dir: Path) -> list[RawNote]:
    """Load the notes written by ``transcribe_raw`` from ``analysis/notes_raw.json``.

    Raises:
        FileNotFoundError: If the notes file does not exist.
        ValueError: If the file has an unsupported format version or malformed content.
    """
    payload: Any = json.loads((Path(song_dir) / _NOTES_RAW).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("format_version") != NOTES_RAW_FORMAT_VERSION:
        raise ValueError(f"Unsupported notes_raw.json format in {song_dir}")
    try:
        return [
            RawNote(
                start=float(note["start"]),
                end=float(note["end"]),
                midi=int(note["midi"]),
                amplitude=float(note["amplitude"]),
            )
            for note in payload["notes"]
        ]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Malformed notes_raw.json in {song_dir}") from exc


def load_notes_raw_source(song_dir: Path) -> ConcreteGuitarSource | None:
    """Return the concrete ``guitar_source`` recorded in ``analysis/notes_raw.json``, if any."""
    path = Path(song_dir) / _NOTES_RAW
    if not path.is_file():
        return None
    try:
        payload: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    source = payload.get("guitar_source")
    return source if source in _CONCRETE_SOURCES else None


def _load_mono_mix(song: Path, guitar_source: ConcreteGuitarSource) -> tuple[np.ndarray, int]:
    """Return the mono signal to transcribe and its sample rate."""
    if guitar_source == "mix":
        full_mix, sample_rate = read_audio(song / _MIX)
        return full_mix.mean(axis=1).astype(np.float32), sample_rate
    guitar, sample_rate = read_audio(song / _GUITAR_STEM)
    extra_paths: tuple[Path, ...] = ()
    if guitar_source == "guitar+other":
        extra_paths = (song / _OTHER_STEM,)
    elif guitar_source == "melodic":
        extra_paths = (song / _REST_STEM, song / _VOCALS_STEM)
    mix = _sum_stems(guitar, sample_rate, extra_paths)
    return mix.mean(axis=1).astype(np.float32), sample_rate


def _sum_stems(base: np.ndarray, base_rate: int, extra_paths: tuple[Path, ...]) -> np.ndarray:
    """Sum ``base`` with each stem in ``extra_paths`` and peak-normalize if above 1.0."""
    mix = base
    for path in extra_paths:
        stem, stem_rate = read_audio(path)
        if stem_rate != base_rate:
            raise ValueError(
                f"Stem sample rates differ: guitar {base_rate} Hz, {path.name} {stem_rate} Hz"
            )
        mix = _sum_padded(mix, stem)
    if extra_paths:
        peak = float(np.max(np.abs(mix))) if mix.size else 0.0
        if peak > 1.0:
            mix = mix / peak
    return mix


def _sum_padded(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """Add two stereo arrays, padding the shorter one with zeros."""
    length = max(first.shape[0], second.shape[0])
    total = np.zeros((length, first.shape[1]), dtype=np.float32)
    total[: first.shape[0]] += first
    total[: second.shape[0]] += second
    return total


def _to_raw_note(event: tuple[Any, ...]) -> RawNote:
    """Convert one Basic Pitch note event ``(start, end, midi, amplitude, bends)``."""
    start, end, pitch, amplitude = event[0], event[1], event[2], event[3]
    return RawNote(
        start=float(start),
        end=float(end),
        midi=int(pitch),
        amplitude=float(amplitude),
    )
