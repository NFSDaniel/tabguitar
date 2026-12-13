"""Bass pitch-class evidence from the bass stem, used by cleanup to find the true low root.

``compute_bass_track`` turns ``stems/bass.flac`` into a ``BassTrack``: one 12-bin
pitch-class profile per analysis frame. A distorted, low-cut guitar stem often shows a
power-chord root an octave too high, while the bass stem is clean, so the bass pitch
class at an onset confirms which root the band actually plays. ``BassTrack`` is plain
data, so cleanup stays pure and testable without audio.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tabstudio.audio_io import read_audio

BASS_STEM = Path("stems") / "bass.flac"

_WINDOW = 8192
_NFFT = 16384
_HOP_SEC = 0.025
_LOW_MIDI = 28
_HIGH_MIDI = 55
_HARMONIC_OFFSETS = (0, 12, 19, 24)
_HARMONIC_WEIGHTS = (0.3, 1.0, 1.0, 1.0)
_SILENCE_FLOOR = 1e-4
_BATCH_FRAMES = 512


@dataclass(frozen=True)
class BassTrack:
    """Pitch-class profiles of the bass: ``chroma[i]`` describes the frame starting at ``i * hop_sec``."""

    hop_sec: float
    window_sec: float
    chroma: np.ndarray

    def dominant_pitch_class(
        self, t: float, tolerance_sec: float = 0.05
    ) -> tuple[int, float] | None:
        """Return the strongest pitch class around ``t`` and its share of the profile, or None.

        Frames whose window overlaps ``[t - tolerance_sec, t + tolerance_sec]`` are summed.
        None means there is no usable bass sound there.
        """
        count = len(self.chroma)
        first = max(0, math.floor((t - tolerance_sec - self.window_sec) / self.hop_sec))
        last = min(count - 1, math.ceil((t + tolerance_sec) / self.hop_sec))
        if count == 0 or first > last:
            return None
        profile = self.chroma[first : last + 1].sum(axis=0)
        total = float(profile.sum())
        if total <= 0.0:
            return None
        best = int(np.argmax(profile))
        return best, float(profile[best]) / total


def compute_bass_track(song_dir: Path) -> BassTrack | None:
    """Analyse ``stems/bass.flac`` of ``song_dir``; return None if the stem does not exist."""
    path = Path(song_dir) / BASS_STEM
    if not path.is_file():
        return None
    audio, sample_rate = read_audio(path)
    mono = audio.mean(axis=1).astype(np.float32)
    return BassTrack(
        hop_sec=_HOP_SEC,
        window_sec=_WINDOW / sample_rate,
        chroma=_pitch_class_profiles(mono, sample_rate),
    )


def _pitch_class_profiles(mono: np.ndarray, sample_rate: int) -> np.ndarray:
    """Return an array ``(frames, 12)`` of harmonic-summed bass pitch-class energy."""
    hop = round(_HOP_SEC * sample_rate)
    padded = np.concatenate([mono, np.zeros(_WINDOW, dtype=np.float32)])
    frame_count = max(0, (len(mono) - 1) // hop + 1)
    window = np.hanning(_WINDOW).astype(np.float32)
    bins = _semitone_bins(sample_rate)
    pitch_class = np.arange(_LOW_MIDI, _HIGH_MIDI + 1) % 12
    out = np.zeros((frame_count, 12), dtype=np.float32)
    for begin in range(0, frame_count, _BATCH_FRAMES):
        stop = min(frame_count, begin + _BATCH_FRAMES)
        starts = np.arange(begin, stop) * hop
        frames = np.stack([padded[s : s + _WINDOW] for s in starts]) * window
        magnitude = np.abs(np.fft.rfft(frames, n=_NFFT, axis=1))
        scores = np.zeros((stop - begin, len(pitch_class)), dtype=np.float32)
        for weight, harmonic_bins in zip(_HARMONIC_WEIGHTS, bins, strict=True):
            scores += weight * magnitude[:, harmonic_bins]
        energy = np.sqrt(np.mean(frames**2, axis=1))
        for index, value in enumerate(pitch_class):
            out[begin:stop, value] += scores[:, index]
        out[begin:stop][energy < _SILENCE_FLOOR] = 0.0
    return out


def _semitone_bins(sample_rate: int) -> list[np.ndarray]:
    """For each harmonic offset, the FFT bin of that harmonic of every candidate bass pitch."""
    bin_hz = sample_rate / _NFFT
    result = []
    for offset in _HARMONIC_OFFSETS:
        midis = np.arange(_LOW_MIDI, _HIGH_MIDI + 1) + offset
        hz = 440.0 * 2.0 ** ((midis - 69) / 12.0)
        result.append(np.minimum(np.rint(hz / bin_hz).astype(np.int64), _NFFT // 2))
    return result
