"""Tests for the guitar-presence check (guitar stem RMS against the mix RMS)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from tabstudio.audio_io import CANONICAL_SR, write_flac
from tabstudio.guitar_presence import (
    GUITAR_STEM,
    MIX,
    OTHER_STEM,
    OUTPUT,
    REST_STEM,
    VOCALS_STEM,
    WEAK_RATIO,
    file_rms,
    measure,
    resolve_guitar_source,
    sum_rms,
    write_guitar_presence,
)


def _sine(amplitude: float, seconds: float = 3.0, freq: float = 220.0) -> np.ndarray:
    """Return a stereo sine of the given peak amplitude, longer than one read block."""
    t = np.arange(int(seconds * CANONICAL_SR)) / CANONICAL_SR
    mono = (amplitude * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
    return np.stack([mono, mono], axis=1)


def _song(tmp_path: Path, guitar_amp: float, mix_amp: float, other_amp: float = 0.0) -> Path:
    song_dir = tmp_path / "song"
    write_flac(song_dir / GUITAR_STEM, _sine(guitar_amp), CANONICAL_SR)
    write_flac(song_dir / OTHER_STEM, _sine(other_amp), CANONICAL_SR)
    write_flac(song_dir / MIX, _sine(mix_amp), CANONICAL_SR)
    return song_dir


def test_file_rms_of_a_sine_is_peak_over_root_two(tmp_path: Path) -> None:
    path = tmp_path / "sine.flac"
    write_flac(path, _sine(0.5), CANONICAL_SR)
    assert file_rms(path) == pytest.approx(0.5 / math.sqrt(2.0), rel=1e-3)


def test_file_rms_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        file_rms(tmp_path / "missing.flac")


def test_measure_threshold_boundary() -> None:
    assert measure(0.071, 1.0).weak is True
    assert measure(WEAK_RATIO, 1.0).weak is False
    assert measure(0.5, 1.0).weak is False
    assert measure(0.1, 0.5).ratio == pytest.approx(0.2)


def test_measure_silent_mix_counts_as_weak() -> None:
    presence = measure(0.0, 0.0)
    assert presence.ratio == 0.0
    assert presence.weak is True


def test_write_guitar_presence_quiet_guitar_is_weak(tmp_path: Path) -> None:
    song_dir = _song(tmp_path, guitar_amp=0.02, mix_amp=0.4)
    presence = write_guitar_presence(song_dir)
    assert presence.weak is True
    assert presence.ratio == pytest.approx(0.05, rel=1e-2)
    saved = json.loads((song_dir / OUTPUT).read_text(encoding="utf-8"))
    assert saved == {
        "guitar_rms": presence.guitar_rms,
        "mix_rms": presence.mix_rms,
        "ratio": presence.ratio,
        "weak": True,
        "source_used": "guitar",
    }
    assert not (song_dir / OUTPUT).with_name(OUTPUT.name + ".tmp").exists()


def test_write_guitar_presence_clear_guitar_is_not_weak(tmp_path: Path) -> None:
    song_dir = _song(tmp_path, guitar_amp=0.3, mix_amp=0.5)
    presence = write_guitar_presence(song_dir)
    assert presence.weak is False
    assert json.loads((song_dir / OUTPUT).read_text(encoding="utf-8"))["weak"] is False


def test_write_guitar_presence_missing_stem_raises_and_writes_nothing(tmp_path: Path) -> None:
    song_dir = _song(tmp_path, guitar_amp=0.3, mix_amp=0.5)
    (song_dir / GUITAR_STEM).unlink()
    with pytest.raises(FileNotFoundError):
        write_guitar_presence(song_dir)
    assert not (song_dir / OUTPUT).exists()


def test_sum_rms_adds_signals_before_rms(tmp_path: Path) -> None:
    first = tmp_path / "a.flac"
    second = tmp_path / "b.flac"
    write_flac(first, _sine(0.2, freq=220.0), CANONICAL_SR)
    write_flac(second, _sine(0.3, freq=220.0), CANONICAL_SR)
    assert sum_rms((first, second)) == pytest.approx(0.5 / math.sqrt(2.0), rel=1e-3)


def test_resolve_guitar_source_chooses_by_threshold(tmp_path: Path) -> None:
    clear = _song(tmp_path / "clear", guitar_amp=0.12, mix_amp=1.0, other_amp=0.0)
    assert resolve_guitar_source(clear) == "guitar"

    with_other = _song(tmp_path / "other", guitar_amp=0.05, mix_amp=1.0, other_amp=0.10)
    assert resolve_guitar_source(with_other) == "guitar+other"

    melodic = _song(tmp_path / "melodic", guitar_amp=0.05, mix_amp=1.0, other_amp=0.04)
    assert resolve_guitar_source(melodic) == "melodic"

    silent = _song(tmp_path / "silent", guitar_amp=0.0, mix_amp=0.0, other_amp=0.0)
    assert resolve_guitar_source(silent) == "melodic"


def _melodic_song(tmp_path: Path, *, guitar: float, rest: float, vocals: float, mix: float) -> Path:
    song_dir = _song(tmp_path, guitar_amp=guitar, mix_amp=mix, other_amp=0.0)
    write_flac(song_dir / REST_STEM, _sine(rest), CANONICAL_SR)
    write_flac(song_dir / VOCALS_STEM, _sine(vocals), CANONICAL_SR)
    return song_dir


def test_resolve_uses_the_full_mix_when_guitar_and_melodic_stems_are_both_weak(
    tmp_path: Path,
) -> None:
    song = _melodic_song(tmp_path, guitar=0.01, rest=0.001, vocals=0.001, mix=1.0)

    assert resolve_guitar_source(song) == "mix"


def test_resolve_keeps_melodic_when_vocals_and_rest_are_strong(tmp_path: Path) -> None:
    song = _melodic_song(tmp_path, guitar=0.01, rest=0.2, vocals=0.3, mix=1.0)

    assert resolve_guitar_source(song) == "melodic"


def test_resolve_keeps_melodic_when_the_melodic_stems_are_missing(tmp_path: Path) -> None:
    song = _song(tmp_path, guitar_amp=0.01, mix_amp=1.0, other_amp=0.0)

    assert resolve_guitar_source(song) == "melodic"


def test_calibration_points_straddle_the_threshold() -> None:
    # Measured on this machine: GuitarSet acoustic-guitar recordings keep 0.95-1.00 of the mix
    # energy in the guitar stem after Demucs; a pop song with no guitar measured 0.071.
    assert measure(0.946, 1.0).weak is False
    assert measure(1.005, 1.0).weak is False
    assert measure(0.071, 1.0).weak is True
    assert 0.071 < WEAK_RATIO < 0.946
