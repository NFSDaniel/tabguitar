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
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

import numpy as np
import soundfile as sf

from tabstudio.audio_io import read_audio
from tabstudio.models import basic_pitch_model_path
from tabstudio.stages import StageStore

GuitarSource = Literal["guitar", "guitar+other"]

ONSET_THRESHOLD = 0.3
FRAME_THRESHOLD = 0.2
MIN_NOTE_LENGTH_MS = 50.0
NOTES_RAW_FORMAT_VERSION = 1
STAGE_VERSION = 1

_GUITAR_SOURCES: tuple[str, ...] = get_args(GuitarSource)
_GUITAR_STEM = Path("stems") / "guitar.flac"
_OTHER_STEM = Path("analysis") / "other.flac"
_NOTES_RAW = Path("analysis") / "notes_raw.json"
_TEMP_WAV = "transcribe_tmp.wav"


@dataclass(frozen=True)
class RawNote:
    """One transcribed note: times in seconds, MIDI pitch and amplitude in [0, 1]."""

    start: float
    end: float
    midi: int
    amplitude: float


def transcribe_raw(song_dir: Path, *, guitar_source: GuitarSource) -> list[RawNote]:
    """Transcribe the guitar stem of ``song_dir`` and store the raw notes as JSON.

    With ``"guitar+other"`` the ``analysis/other.flac`` track is added to the guitar
    stem before transcription. The notes are sorted by (start, midi, end), written
    atomically to ``analysis/notes_raw.json`` and returned. The temporary WAV is
    removed on success and on failure.

    Raises:
        ValueError: If ``guitar_source`` is unknown or the two stems differ in sample rate.
        FileNotFoundError: If a required stem file is missing.
        ModelMissingError: If the Basic Pitch model file is not available offline.
    """
    if guitar_source not in _GUITAR_SOURCES:
        raise ValueError(f"guitar_source must be one of {_GUITAR_SOURCES}, got {guitar_source!r}")
    song = Path(song_dir)
    mono, sample_rate = _load_mono_mix(song, guitar_source)
    model_path = basic_pitch_model_path()

    from basic_pitch import inference

    wav_path = song / _TEMP_WAV
    try:
        sf.write(str(wav_path), mono, sample_rate, subtype="FLOAT")
        _, _, note_events = inference.predict(
            wav_path,
            model_path,
            onset_threshold=ONSET_THRESHOLD,
            frame_threshold=FRAME_THRESHOLD,
            minimum_note_length=MIN_NOTE_LENGTH_MS,
            melodia_trick=True,
        )
    finally:
        wav_path.unlink(missing_ok=True)

    notes = sorted(
        (_to_raw_note(event) for event in note_events),
        key=lambda note: (note.start, note.midi, note.end),
    )
    payload = {
        "format_version": NOTES_RAW_FORMAT_VERSION,
        "guitar_source": guitar_source,
        "onset_threshold": ONSET_THRESHOLD,
        "frame_threshold": FRAME_THRESHOLD,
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


def _load_mono_mix(song: Path, guitar_source: GuitarSource) -> tuple[np.ndarray, int]:
    """Return the mono signal to transcribe and its sample rate."""
    guitar, sample_rate = read_audio(song / _GUITAR_STEM)
    mix = guitar
    if guitar_source == "guitar+other":
        other, other_rate = read_audio(song / _OTHER_STEM)
        if other_rate != sample_rate:
            raise ValueError(
                f"Stem sample rates differ: guitar {sample_rate} Hz, other {other_rate} Hz"
            )
        mix = _sum_padded(guitar, other)
        peak = float(np.max(np.abs(mix))) if mix.size else 0.0
        if peak > 1.0:
            mix = mix / peak
    return mix.mean(axis=1).astype(np.float32), sample_rate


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
