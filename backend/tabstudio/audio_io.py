"""Audio decoding and canonical storage for TabStudio.

Songs are stored on disk as stereo FLAC, PCM_24, 44100 Hz. ``decode_to_canonical``
turns any readable source file into that form, ``read_audio`` loads a file as
float32 stereo at its own sample rate, ``write_flac`` stores arrays atomically,
and ``file_song_id`` derives a stable song id from the file content.

Error policy: a missing source raises ``FileNotFoundError``. A file whose
extension is not a known audio extension and that libsndfile cannot open raises
``UnsupportedFormatError``. A file with a known audio extension that cannot be
opened or decoded, or that holds no samples, raises ``DecodeError``.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

CANONICAL_SR = 44100
MAX_DURATION_SEC = 600.0

_CANONICAL_CHANNELS = 2
_CANONICAL_FORMAT = "FLAC"
_CANONICAL_SUBTYPE = "PCM_24"
_HASH_CHUNK_BYTES = 1024 * 1024
_SONG_ID_LENGTH = 16
_KNOWN_AUDIO_SUFFIXES = frozenset(
    {
        ".wav",
        ".wave",
        ".w64",
        ".flac",
        ".mp3",
        ".ogg",
        ".oga",
        ".opus",
        ".aif",
        ".aiff",
        ".aifc",
        ".au",
        ".caf",
        ".snd",
    }
)


class AudioError(Exception):
    """Base class for audio import and storage failures."""


class UnsupportedFormatError(AudioError):
    """Raised when the file is in a container that cannot be read."""


class TooLongError(AudioError):
    """Raised when the audio is longer than the allowed maximum duration."""


class DecodeError(AudioError):
    """Raised when a known audio file is corrupt, empty or cannot be decoded."""


@dataclass(frozen=True)
class AudioInfo:
    """Properties of a canonical FLAC written by ``decode_to_canonical``."""

    duration_sec: float
    sample_rate: int
    channels: int
    source_sample_rate: int
    source_channels: int


def decode_to_canonical(
    src: Path, dst_flac: Path, max_duration_sec: float = MAX_DURATION_SEC
) -> AudioInfo:
    """Decode ``src`` and write it to ``dst_flac`` as stereo 44100 Hz FLAC PCM_24.

    Mono input is duplicated to both channels. Input with more than two channels
    is downmixed: the average of channels 0, 2, 4, ... becomes the left channel
    and the average of channels 1, 3, 5, ... becomes the right channel. Sources at
    other sample rates are resampled with soxr (quality 'HQ'). The result is
    clipped to [-1, 1] and written atomically.

    Raises:
        FileNotFoundError: If ``src`` does not exist.
        UnsupportedFormatError: If ``src`` is not a readable audio container.
        DecodeError: If ``src`` is corrupt or holds no samples.
        TooLongError: If the audio is longer than ``max_duration_sec``. Checked
            before decoding and again after decoding.
    """
    frames, source_sr = _probe(src)
    _check_duration(frames / source_sr, src, max_duration_sec)

    data, source_sr = _read_float(src)
    _check_duration(data.shape[0] / source_sr, src, max_duration_sec)

    stereo = _to_stereo(data)
    if source_sr != CANONICAL_SR:
        stereo = soxr.resample(stereo, source_sr, CANONICAL_SR, quality="HQ")
    canonical = _clip(stereo)
    write_flac(dst_flac, canonical, CANONICAL_SR)

    return AudioInfo(
        duration_sec=canonical.shape[0] / CANONICAL_SR,
        sample_rate=CANONICAL_SR,
        channels=_CANONICAL_CHANNELS,
        source_sample_rate=source_sr,
        source_channels=data.shape[1],
    )


def read_audio(path: Path) -> tuple[np.ndarray, int]:
    """Load ``path`` as float32 stereo frames of shape ``(frames, 2)``.

    The sample rate is returned unchanged; no resampling is done. Non-stereo
    input is converted with the same rules as ``decode_to_canonical``.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        UnsupportedFormatError: If ``path`` is not a readable audio container.
        DecodeError: If ``path`` is corrupt or holds no samples.
    """
    _probe(path)
    data, sr = _read_float(path)
    return _to_stereo(data), sr


def write_flac(path: Path, data: np.ndarray, sr: int) -> None:
    """Atomically write audio as 24-bit FLAC, creating parent folders as needed.

    ``data`` may be shaped ``(frames,)``, ``(frames, 1)`` or ``(frames, 2)``; the
    channel count written is the one given. Values are clipped to [-1, 1].

    Raises:
        ValueError: If ``sr`` is not positive or ``data`` has an unsupported shape.
        OSError: If the file cannot be written; no partial file is left behind.
    """
    if sr <= 0:
        raise ValueError(f"Sample rate must be positive, got {sr}")
    array = np.asarray(data, dtype=np.float32)
    if array.ndim == 2 and array.shape[1] not in (1, 2):
        raise ValueError(f"Expected 1 or 2 channels, got shape {array.shape}")
    if array.ndim not in (1, 2):
        raise ValueError(f"Expected shape (frames,) or (frames, channels), got {array.shape}")
    _atomic_write_flac(path, _clip(array), sr)


def file_song_id(path: Path) -> str:
    """Return a 16-character hex id derived from the SHA-256 of the file content."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()[:_SONG_ID_LENGTH]


def _probe(path: Path) -> tuple[int, int]:
    """Return ``(frames, sample_rate)`` from the header without decoding samples."""
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")
    try:
        info = sf.info(str(path))
    except (RuntimeError, ValueError) as exc:
        if path.suffix.lower() in _KNOWN_AUDIO_SUFFIXES:
            raise DecodeError(f"Cannot read {path.name}: {exc}") from exc
        raise UnsupportedFormatError(f"Unsupported audio format: {path.name}") from exc
    return int(info.frames), int(info.samplerate)


def _read_float(path: Path) -> tuple[np.ndarray, int]:
    """Decode all samples as float32 with shape ``(frames, channels)``."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except (RuntimeError, ValueError) as exc:
        raise DecodeError(f"Cannot decode {path.name}: {exc}") from exc
    if data.shape[0] == 0:
        raise DecodeError(f"{path.name} contains no audio samples")
    return data, int(sr)


def _check_duration(duration_sec: float, src: Path, max_duration_sec: float) -> None:
    """Raise TooLongError when the duration exceeds the limit."""
    if duration_sec > max_duration_sec:
        raise TooLongError(
            f"{src.name} is {duration_sec:.1f} s long; the limit is {max_duration_sec:.1f} s"
        )


def _to_stereo(data: np.ndarray) -> np.ndarray:
    """Convert ``(frames, channels)`` audio to float32 ``(frames, 2)``."""
    channels = data.shape[1]
    if channels == _CANONICAL_CHANNELS:
        return data
    if channels == 1:
        return np.repeat(data, 2, axis=1)
    left = data[:, 0::2].mean(axis=1)
    right = data[:, 1::2].mean(axis=1)
    return np.stack([left, right], axis=1).astype(np.float32)


def _clip(data: np.ndarray) -> np.ndarray:
    """Clip samples to [-1, 1] and return float32."""
    return np.clip(data, -1.0, 1.0).astype(np.float32)


def _atomic_write_flac(path: Path, data: np.ndarray, sr: int) -> None:
    """Write to ``<name>.tmp`` and rename over ``path``; remove the tmp on failure."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(tmp), data, sr, format=_CANONICAL_FORMAT, subtype=_CANONICAL_SUBTYPE)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
