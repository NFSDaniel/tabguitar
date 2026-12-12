"""Tests for tabstudio.click: peak timing, length, accents, range, truncation, determinism."""

from __future__ import annotations

import numpy as np
from tabstudio.click import render_click
from tabstudio.song_model import Beat, BeatMap

SR = 44100
PEAK_TOLERANCE_SEC = 0.001
SEARCH_RADIUS_SEC = 0.05


def _beat_map(*beats: tuple[float, bool]) -> BeatMap:
    return BeatMap(
        tempo_bpm_median=120.0,
        beats=tuple(Beat(t=t, downbeat=downbeat, extrapolated=False) for t, downbeat in beats),
    )


def _peak_index(track: np.ndarray, t: float) -> int:
    """Index of the largest absolute sample within the search window around ``t``."""
    centre = round(t * SR)
    lo = max(0, centre - round(SEARCH_RADIUS_SEC * SR))
    hi = min(len(track), centre + round(SEARCH_RADIUS_SEC * SR))
    return lo + int(np.argmax(np.abs(track[lo:hi])))


def test_peaks_fall_on_beat_times() -> None:
    times = [0.5, 1.0, 1.25, 2.0]
    beat_map = _beat_map(*((t, i == 0) for i, t in enumerate(times)))
    track = render_click(beat_map, duration_sec=3.0, sr=SR)
    for t in times:
        peak_sec = _peak_index(track, t) / SR
        assert abs(peak_sec - t) <= PEAK_TOLERANCE_SEC, f"peak at {peak_sec}, beat at {t}"


def test_length_equals_duration() -> None:
    beat_map = _beat_map((0.1, True), (0.6, False))
    track = render_click(beat_map, duration_sec=1.2345, sr=SR)
    assert track.dtype == np.float32
    assert len(track) == round(1.2345 * SR)


def test_length_respects_custom_sample_rate() -> None:
    track = render_click(_beat_map((0.2, False)), duration_sec=2.0, sr=22050)
    assert len(track) == 44100


def test_downbeat_is_louder_than_normal_beat() -> None:
    beat_map = _beat_map((0.5, True), (1.0, False))
    track = render_click(beat_map, duration_sec=1.5, sr=SR)
    downbeat_peak = np.max(np.abs(track[round(0.5 * SR) - 50 : round(0.5 * SR) + 50]))
    normal_peak = np.max(np.abs(track[round(1.0 * SR) - 50 : round(1.0 * SR) + 50]))
    assert downbeat_peak > normal_peak


def test_out_of_range_beats_are_ignored() -> None:
    beat_map = _beat_map((-0.5, True), (3.5, True), (4.0, False))
    track = render_click(beat_map, duration_sec=3.0, sr=SR)
    assert len(track) == round(3.0 * SR)
    assert np.all(track == 0.0)


def test_beat_at_exact_bounds_is_kept() -> None:
    beat_map = _beat_map((0.0, True))
    track = render_click(beat_map, duration_sec=1.0, sr=SR)
    assert np.max(np.abs(track)) > 0.5
    assert _peak_index(track, 0.0) == 0


def test_empty_beat_list_gives_silence_of_right_length() -> None:
    track = render_click(BeatMap(tempo_bpm_median=120.0, beats=()), duration_sec=2.5, sr=SR)
    assert len(track) == round(2.5 * SR)
    assert np.all(track == 0.0)


def test_click_near_end_is_truncated_not_wrapped() -> None:
    duration = 1.0
    beat_map = _beat_map((duration - 0.005, True))
    track = render_click(beat_map, duration_sec=duration, sr=SR)
    assert len(track) == round(duration * SR)
    assert np.max(np.abs(track[-50:])) > 0.1
    assert np.all(track[:200] == 0.0), "tail of the click wrapped to the start of the track"


def test_output_is_clipped_to_unit_range() -> None:
    beat_map = _beat_map(*((0.5, True) for _ in range(20)))
    track = render_click(beat_map, duration_sec=1.0, sr=SR)
    assert np.max(np.abs(track)) <= 1.0


def test_render_is_deterministic() -> None:
    beat_map = _beat_map((0.25, True), (0.75, False), (1.1, False))
    first = render_click(beat_map, duration_sec=1.5, sr=SR)
    second = render_click(beat_map, duration_sec=1.5, sr=SR)
    np.testing.assert_array_equal(first, second)


def test_negative_duration_is_rejected() -> None:
    try:
        render_click(_beat_map(), duration_sec=-1.0, sr=SR)
    except ValueError:
        return
    raise AssertionError("expected ValueError for negative duration")


def test_length_rounds_to_nearest_sample() -> None:
    track = render_click(_beat_map(), duration_sec=1.00002, sr=SR)
    assert len(track) == 44101


def test_overlapping_clicks_add_then_clip() -> None:
    beat_map = _beat_map((0.5, False), (0.5, False))
    track = render_click(beat_map, duration_sec=1.0, sr=SR)
    assert abs(float(track[round(0.5 * SR)]) - 1.0) < 1e-3
    assert np.max(np.abs(track)) <= 1.0


def test_downbeat_pitch_is_higher_than_normal_beat() -> None:
    beat_map = _beat_map((0.25, True), (0.75, False))
    track = render_click(beat_map, duration_sec=1.0, sr=SR)

    def dominant_freq(onset_sec: float) -> float:
        start = round(onset_sec * SR)
        segment = track[start : start + 1024].astype(np.float64)
        spectrum = np.abs(np.fft.rfft(segment))
        freqs = np.fft.rfftfreq(len(segment), d=1.0 / SR)
        return float(freqs[int(np.argmax(spectrum))])

    assert dominant_freq(0.25) > dominant_freq(0.75) + 400.0


def test_peak_sample_is_exact_beat_sample() -> None:
    for t in (0.123456, 0.5, 1.777):
        track = render_click(_beat_map((t, False)), duration_sec=2.0, sr=SR)
        assert int(np.argmax(np.abs(track))) == round(t * SR)
