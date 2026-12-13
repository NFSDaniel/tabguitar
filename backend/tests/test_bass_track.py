"""Tests for tabstudio.bass_track: pitch-class detection on synthetic bass tones."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from tabstudio.audio_io import write_flac
from tabstudio.bass_track import compute_bass_track

SR = 44100


def _tone(midi: int, seconds: float) -> np.ndarray:
    """Return a bass-like tone: fundamental plus three harmonics."""
    t = np.arange(int(seconds * SR)) / SR
    f0 = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    return sum(np.sin(2 * np.pi * f0 * h * t) / h for h in (1, 2, 3, 4)) * 0.2


def test_missing_bass_stem_gives_none(tmp_path: Path) -> None:
    assert compute_bass_track(tmp_path) is None


def test_pitch_class_follows_the_played_notes(tmp_path: Path) -> None:
    audio = np.concatenate([_tone(40, 1.0), _tone(45, 1.0), _tone(43, 1.0)])
    write_flac(tmp_path / "stems" / "bass.flac", np.stack([audio, audio], axis=1), SR)

    track = compute_bass_track(tmp_path)

    assert track is not None
    found = [track.dominant_pitch_class(t) for t in (0.5, 1.5, 2.5)]
    assert [item[0] for item in found if item is not None] == [4, 9, 7]


def test_silence_has_no_pitch_class(tmp_path: Path) -> None:
    silence = np.zeros((SR, 2), dtype=np.float32)
    write_flac(tmp_path / "stems" / "bass.flac", silence, SR)

    track = compute_bass_track(tmp_path)

    assert track is not None
    assert track.dominant_pitch_class(0.5) is None
