"""Tests for the synthetic audio generator that provides ground truth for TabStudio."""

import math
from typing import Any

import numpy as np
import pytest
from tests.support.synth import click, distort, karplus_strong, render

SR = 44100


def _spec(**overrides: Any) -> dict[str, Any]:
    """Build a render spec with constant 120 BPM, 4/4, two bars and no notes."""
    spec: dict[str, Any] = {
        "start_bpm": 120.0,
        "end_bpm": 120.0,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": 2,
        "notes": [],
        "distortion": 0.0,
    }
    spec.update(overrides)
    return spec


def test_constant_tempo_beats_on_grid() -> None:
    _, truth = render(_spec(), SR)
    beats = np.array(truth["beats"])
    assert len(beats) == 8
    assert np.allclose(beats, np.arange(8) * 0.5, atol=1.0 / SR, rtol=0.0)
    assert truth["downbeats"] == pytest.approx([0.0, 2.0], abs=1.0 / SR)


def test_pickup_shifts_downbeats() -> None:
    _, truth = render(_spec(pickup_beats=1), SR)
    beats = truth["beats"]
    assert len(truth["downbeats"]) == 2
    assert truth["downbeats"] == pytest.approx([beats[1], beats[5]], abs=1.0 / SR)


def test_tempo_ramp_intervals_strictly_decrease() -> None:
    _, truth = render(_spec(start_bpm=100.0, end_bpm=130.0, n_bars=4), SR)
    intervals = np.diff(np.array(truth["beats"]))
    assert np.all(np.diff(intervals) < 0)


@pytest.mark.parametrize("midi", [40, 52, 64, 76])
def test_karplus_strong_pitch_within_one_percent(midi: int) -> None:
    x = karplus_strong(midi, 1.0, SR, seed=0).astype(np.float64)
    n_fft = 8 * len(x)
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x)), n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / SR)
    peak = freqs[int(np.argmax(spectrum))]
    expected = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    assert abs(peak - expected) / expected < 0.01


def test_karplus_strong_is_deterministic_per_seed() -> None:
    a = karplus_strong(60, 0.5, SR, seed=3)
    b = karplus_strong(60, 0.5, SR, seed=3)
    c = karplus_strong(60, 0.5, SR, seed=4)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_render_is_deterministic() -> None:
    spec = _spec(n_bars=1, notes=[(0, 0, 8, 48), (0, 8, 8, 55)], distortion=3.0)
    stems_a, truth_a = render(spec, SR)
    stems_b, truth_b = render(spec, SR)
    for key in stems_a:
        assert np.array_equal(stems_a[key], stems_b[key])
    assert truth_a == truth_b


def test_note_onsets_follow_beat_grid() -> None:
    _, truth = render(_spec(n_bars=1, notes=[(0, 4, 4, 60)]), SR)
    note = truth["notes"][0]
    assert note["t_onset"] == pytest.approx(0.5, abs=1.0 / SR)
    assert note["t_offset"] == pytest.approx(1.0, abs=1.0 / SR)
    assert note["midi"] == 60
    assert note["bar"] == 0
    assert note["pos16"] == 4
    assert note["dur16"] == 4


def test_stem_lengths_and_drum_energy_on_downbeats() -> None:
    spec = _spec(n_bars=2, notes=[(0, 0, 4, 64), (1, 8, 8, 67)], distortion=2.0)
    stems, truth = render(spec, SR)
    expected_len = math.ceil(truth["duration_sec"] * SR)
    assert len(stems["guitar"]) == expected_len
    assert len(stems["drums"]) == expected_len
    assert np.max(np.abs(stems["guitar"])) <= 0.9 + 1e-6
    window = SR // 100
    for downbeat in truth["downbeats"]:
        start = round(downbeat * SR)
        assert np.max(np.abs(stems["drums"][start : start + window])) > 0.1


def test_distort_is_bounded_and_identity_at_zero_drive() -> None:
    x = np.linspace(-3.0, 3.0, 1001).astype(np.float32)
    assert np.array_equal(distort(x, 0.0), x)
    shaped = distort(x, 4.0)
    assert shaped.dtype == np.float32
    assert np.all(np.abs(shaped) <= 1.0)


def test_accent_click_is_louder_than_plain_click() -> None:
    accent = click(SR, accent=True)
    plain = click(SR, accent=False)
    assert np.max(np.abs(accent)) > np.max(np.abs(plain))
