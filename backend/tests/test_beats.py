"""Tests for tabstudio.beats: grid construction, beat_this detection and beats.json storage.

Fast tests build raw beats by hand and replace ``beat_this.inference.Audio2Beats`` with a
stub. The slow test runs the real offline beat_this model on a synthetic tempo ramp.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, ClassVar

import beat_this.inference
import mir_eval.beat
import numpy as np
import pytest
from tabstudio.audio_io import read_audio, write_flac
from tabstudio.beats import (
    BeatGrid,
    RawBeats,
    build_beat_grid,
    constant_tempo_beats,
    detect_beats,
    is_grid_plausible,
    load_beats_raw,
    plausible_beats,
)
from tabstudio.models import ModelMissingError
from tests.support.synth import render

SR = 44100


def _regular(count: int, step: float, start: float = 0.0) -> tuple[float, ...]:
    """Return ``count`` evenly spaced beat times."""
    return tuple(start + k * step for k in range(count))


def _flags(grid: BeatGrid) -> list[bool]:
    """Return the downbeat flag of every beat in the grid."""
    return [beat.downbeat for beat in grid.beats]


def _extrapolated(grid: BeatGrid) -> list[bool]:
    """Return the extrapolated flag of every beat in the grid."""
    return [beat.extrapolated for beat in grid.beats]


def test_pickup_gets_three_extrapolated_beats_before_measure_one() -> None:
    raw = RawBeats(beats=_regular(13, 0.5, start=0.2), downbeats=(0.7, 2.7, 4.7))

    grid = build_beat_grid(raw, duration=10.0)

    assert grid.beats_per_bar == 4
    assert len(grid.beats) == 16
    assert len(grid.beats) % grid.beats_per_bar == 0
    assert [beat.extrapolated for beat in grid.beats[:3]] == [True, True, True]
    assert all(not beat.extrapolated for beat in grid.beats[3:16])
    assert grid.beats[0].t == pytest.approx(-1.3)
    assert grid.beats[3].t == pytest.approx(0.2)
    times = np.array([beat.t for beat in grid.beats])
    assert np.all(np.diff(times) > 0)
    assert _flags(grid) == [i % 4 == 0 for i in range(16)]
    assert grid.beats[4].t == pytest.approx(0.7)
    assert grid.beats[4].downbeat and not grid.beats[4].extrapolated


def test_no_pickup_in_four_four_adds_no_extrapolated_beats() -> None:
    raw = RawBeats(beats=_regular(16, 0.5), downbeats=(0.0, 2.0, 4.0, 6.0))

    grid = build_beat_grid(raw, duration=8.0)

    assert grid.beats_per_bar == 4
    assert len(grid.beats) == 16
    assert not any(_extrapolated(grid))
    assert _flags(grid) == [i % 4 == 0 for i in range(16)]


def test_three_four_downbeats_give_grouping_of_three() -> None:
    raw = RawBeats(beats=_regular(12, 0.5), downbeats=(0.0, 1.5, 3.0, 4.5, 6.0, 7.5))

    grid = build_beat_grid(raw, duration=6.0)

    assert grid.beats_per_bar == 3
    assert len(grid.beats) == 12
    assert _flags(grid) == [i % 3 == 0 for i in range(12)]
    assert not any(_extrapolated(grid))


def test_inconsistent_downbeat_spacing_defaults_to_four() -> None:
    # Downbeat beat indices 0, 4, 9, 12, 18, 20 give spacings 4, 5, 3, 6, 2.
    raw = RawBeats(beats=_regular(24, 0.5), downbeats=tuple(0.5 * i for i in (0, 4, 9, 12, 18, 20)))

    grid = build_beat_grid(raw, duration=12.0)

    assert grid.beats_per_bar == 4
    assert _flags(grid) == [i % 4 == 0 for i in range(len(grid.beats))]


def test_tie_between_three_and_four_defaults_to_four() -> None:
    # Downbeat beat indices 0, 3, 7 give spacings 3 and 4, each appearing once.
    raw = RawBeats(beats=_regular(12, 0.5), downbeats=(0.0, 1.5, 3.5))

    grid = build_beat_grid(raw, duration=6.0)

    assert grid.beats_per_bar == 4


def test_no_downbeats_defaults_to_four_with_anchor_at_first_beat() -> None:
    raw = RawBeats(beats=_regular(8, 0.5), downbeats=())

    grid = build_beat_grid(raw, duration=4.0)

    assert grid.beats_per_bar == 4
    assert len(grid.beats) == 8
    assert not any(_extrapolated(grid))
    assert _flags(grid) == [i % 4 == 0 for i in range(8)]


def test_downbeats_far_from_any_beat_are_ignored() -> None:
    raw = RawBeats(beats=_regular(12, 0.5), downbeats=(0.0, 2.0, 100.0, 4.0))

    grid = build_beat_grid(raw, duration=6.0)

    assert grid.beats_per_bar == 4
    assert not any(_extrapolated(grid))


def test_trailing_partial_bar_is_completed_with_extrapolated_beats() -> None:
    raw = RawBeats(beats=_regular(10, 0.5), downbeats=(0.0, 2.0, 4.0))

    grid = build_beat_grid(raw, duration=5.0)

    assert len(grid.beats) == 12
    assert _extrapolated(grid) == [False] * 10 + [True, True]
    assert grid.beats[9].t == pytest.approx(4.5)
    assert grid.beats[10].t == pytest.approx(5.0)
    assert grid.beats[11].t == pytest.approx(5.5)


def test_constant_120_bpm_grid_has_median_tempo_120() -> None:
    raw = RawBeats(beats=_regular(16, 0.5), downbeats=(0.0, 2.0, 4.0, 6.0))

    grid = build_beat_grid(raw, duration=8.0)

    assert grid.tempo_bpm_median == pytest.approx(120.0)


def test_ramp_intervals_of_real_beats_are_preserved() -> None:
    intervals = np.linspace(0.5, 0.4, 15)
    beats = tuple(float(t) for t in np.concatenate(([0.0], np.cumsum(intervals))))
    raw = RawBeats(beats=beats, downbeats=(beats[0], beats[4], beats[8], beats[12]))

    grid = build_beat_grid(raw, duration=beats[-1] + 1.0)

    real = [beat.t for beat in grid.beats if not beat.extrapolated]
    np.testing.assert_allclose(np.diff(real), intervals, rtol=0, atol=1e-12)
    assert grid.tempo_bpm_median == pytest.approx(60.0 / float(np.median(intervals)))


def test_duplicate_beats_are_dropped_before_grid_is_built() -> None:
    raw = RawBeats(beats=(0.0, 0.5, 0.5, 1.0, 1.5, 1.5, 2.0), downbeats=(0.0, 2.0))

    grid = build_beat_grid(raw, duration=3.0)

    assert [beat.t for beat in grid.beats] == pytest.approx(
        [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]
    )
    assert _extrapolated(grid) == [False] * 5 + [True] * 3


def test_fewer_than_two_distinct_beats_raises() -> None:
    with pytest.raises(ValueError, match="two distinct beats"):
        build_beat_grid(RawBeats(beats=(1.0,), downbeats=()), duration=2.0)
    with pytest.raises(ValueError, match="two distinct beats"):
        build_beat_grid(RawBeats(beats=(1.0, 1.0, 1.0), downbeats=()), duration=2.0)
    with pytest.raises(ValueError, match="two distinct beats"):
        build_beat_grid(RawBeats(beats=(), downbeats=()), duration=2.0)


def test_non_finite_beat_raises() -> None:
    with pytest.raises(ValueError, match="finite"):
        build_beat_grid(RawBeats(beats=(0.0, float("nan"), 1.0), downbeats=()), duration=2.0)


@pytest.mark.parametrize("duration", [0.0, -1.0])
def test_non_positive_duration_raises(duration: float) -> None:
    with pytest.raises(ValueError, match="duration"):
        build_beat_grid(RawBeats(beats=_regular(4, 0.5), downbeats=()), duration=duration)


class _FakeTracker:
    """Stand-in for beat_this's Audio2Beats that records its inputs and returns fixed times."""

    record: ClassVar[dict[str, Any]] = {}
    beats: ClassVar[tuple[float, ...]] = ()
    downbeats: ClassVar[tuple[float, ...]] = ()

    def __init__(self, checkpoint: str, device: str, dbn: bool) -> None:
        self.record["init"] = (checkpoint, device, dbn)

    def __call__(self, audio: np.ndarray, sample_rate: int) -> tuple[np.ndarray, np.ndarray]:
        self.record["audio"] = np.asarray(audio)
        self.record["sample_rate"] = sample_rate
        return np.array(self.beats), np.array(self.downbeats)


@pytest.fixture
def fake_tracker(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> type[_FakeTracker]:
    """Install the stub tracker, a fake checkpoint and a models directory under tmp_path."""
    models_root = tmp_path / "models"
    (models_root / "beat_this").mkdir(parents=True)
    (models_root / "beat_this" / "final0.ckpt").write_bytes(b"fake")
    monkeypatch.setenv("TABSTUDIO_MODELS_DIR", str(models_root))
    _FakeTracker.record = {}
    _FakeTracker.beats = _regular(9, 0.5, start=0.25)
    _FakeTracker.downbeats = (0.25, 2.25)
    monkeypatch.setattr(beat_this.inference, "Audio2Beats", _FakeTracker)
    return _FakeTracker


def _stereo(mono: np.ndarray) -> np.ndarray:
    """Duplicate a mono signal into stereo frames."""
    return np.stack([mono, mono], axis=1).astype(np.float32)


def _make_mix_song(tmp_path: Path) -> Path:
    """Create a song folder holding audio/mix.flac and a drum stem with different content."""
    song = tmp_path / "song"
    rng = np.random.default_rng(3)
    write_flac(song / "audio" / "mix.flac", _stereo(rng.uniform(-0.3, 0.3, SR // 2)), SR)
    write_flac(song / "stems" / "drums.flac", _stereo(np.full(SR // 4, 0.1)), SR)
    return song


def test_detect_beats_writes_json_and_round_trips(
    fake_tracker: type[_FakeTracker], tmp_path: Path
) -> None:
    song = _make_mix_song(tmp_path)

    raw = detect_beats(song)

    assert raw == RawBeats(beats=_FakeTracker.beats, downbeats=_FakeTracker.downbeats)
    payload = json.loads((song / "analysis" / "beats.json").read_text(encoding="utf-8"))
    assert payload == {
        "format_version": 1,
        "source": "mix",
        "beats": list(_FakeTracker.beats),
        "downbeats": list(_FakeTracker.downbeats),
    }
    assert load_beats_raw(song) == raw
    assert fake_tracker.record["init"][1:] == ("cpu", False)
    assert fake_tracker.record["sample_rate"] == SR
    assert fake_tracker.record["audio"].ndim == 1


def test_detect_beats_reads_mix_by_default(
    fake_tracker: type[_FakeTracker], tmp_path: Path
) -> None:
    song = _make_mix_song(tmp_path)

    detect_beats(song)

    mix, _ = _read_mono(song / "audio" / "mix.flac")
    np.testing.assert_allclose(fake_tracker.record["audio"], mix, atol=1e-6)


def test_detect_beats_drums_source_reads_drum_stem(
    fake_tracker: type[_FakeTracker], tmp_path: Path
) -> None:
    song = _make_mix_song(tmp_path)

    raw = detect_beats(song, source="drums")

    drums, _ = _read_mono(song / "stems" / "drums.flac")
    np.testing.assert_allclose(fake_tracker.record["audio"], drums, atol=1e-6)
    assert raw.beats == _FakeTracker.beats
    payload = json.loads((song / "analysis" / "beats.json").read_text(encoding="utf-8"))
    assert payload["source"] == "drums"


def test_detect_beats_rejects_unknown_source(
    fake_tracker: type[_FakeTracker], tmp_path: Path
) -> None:
    song = _make_mix_song(tmp_path)

    with pytest.raises(ValueError, match="source"):
        detect_beats(song, source="vocals")  # type: ignore[arg-type]
    assert not (song / "analysis" / "beats.json").exists()


def test_detect_beats_leaves_no_tmp_file(fake_tracker: type[_FakeTracker], tmp_path: Path) -> None:
    song = _make_mix_song(tmp_path)

    detect_beats(song)

    assert list((song / "analysis").glob("*.tmp")) == []


def test_detect_beats_reports_missing_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty_models = tmp_path / "empty_models"
    empty_models.mkdir()
    monkeypatch.setenv("TABSTUDIO_MODELS_DIR", str(empty_models))
    song = _make_mix_song(tmp_path)

    with pytest.raises(ModelMissingError, match="fetch_models.py"):
        detect_beats(song)


def test_load_beats_raw_rejects_bad_files(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_beats_raw(tmp_path)
    target = tmp_path / "analysis" / "beats.json"
    target.parent.mkdir()
    target.write_text(
        json.dumps({"format_version": 2, "beats": [], "downbeats": []}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Unsupported"):
        load_beats_raw(tmp_path)
    target.write_text(
        json.dumps({"format_version": 1, "beats": "abc", "downbeats": []}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Malformed"):
        load_beats_raw(tmp_path)


def _read_mono(path: Path) -> tuple[np.ndarray, int]:
    """Read a stereo FLAC and return its mono mean and sample rate."""
    audio, sample_rate = read_audio(path)
    return audio.mean(axis=1).astype(np.float32), sample_rate


def _ramp_spec() -> dict[str, Any]:
    """Return a 40-bar 4/4 tempo ramp from 100 to 130 BPM with a few guitar notes."""
    return {
        "start_bpm": 100.0,
        "end_bpm": 130.0,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": 40,
        "notes": [
            (0, 0, 4, 57),
            (0, 4, 4, 60),
            (1, 0, 8, 64),
            (5, 8, 4, 67),
            (20, 0, 8, 62),
        ],
        "distortion": 0.0,
    }


@pytest.mark.slow
def test_real_model_tracks_tempo_ramp(tmp_path: Path) -> None:
    stems, truth = render(_ramp_spec(), SR)
    mix = stems["guitar"] + stems["drums"]
    peak = float(np.max(np.abs(mix)))
    if peak > 1.0:
        mix = mix / peak
    song = tmp_path / "song"
    write_flac(song / "audio" / "mix.flac", _stereo(mix), SR)
    truth_beats = np.asarray(truth["beats"], dtype=np.float64)

    raw = detect_beats(song)

    detected = np.asarray(raw.beats, dtype=np.float64)
    assert mir_eval.beat.f_measure(truth_beats, detected) >= 0.9
    grid = build_beat_grid(raw, duration=float(truth["duration_sec"]))
    assert grid.beats_per_bar == 4
    real = np.array([beat.t for beat in grid.beats if not beat.extrapolated])
    assert mir_eval.beat.f_measure(truth_beats, real) >= 0.9


@pytest.mark.parametrize("spacing", [2, 5, 6])
def test_dominant_spacing_outside_three_or_four_defaults_to_four(spacing: int) -> None:
    downbeats = tuple(k * spacing * 0.5 for k in range(6))
    raw = RawBeats(beats=_regular(6 * spacing + 1, 0.5), downbeats=downbeats)

    assert build_beat_grid(raw, duration=60.0).beats_per_bar == 4


def test_unique_but_non_dominant_spacing_defaults_to_four() -> None:
    # spacings 3,3,4,5,6,2,7: three is the unique mode but covers under half of them.
    indices = [0, 3, 6, 10, 15, 21, 23, 30]
    raw = RawBeats(beats=_regular(40, 0.5), downbeats=tuple(i * 0.5 for i in indices))

    assert build_beat_grid(raw, duration=60.0).beats_per_bar == 4


def test_stray_downbeat_in_three_four_piece_keeps_three() -> None:
    indices = [0, 3, 6, 9, 13, 16, 19, 22]  # one 4-beat spacing among seven
    raw = RawBeats(beats=_regular(30, 0.5), downbeats=tuple(i * 0.5 for i in indices))

    assert build_beat_grid(raw, duration=60.0).beats_per_bar == 3


def test_anchor_is_first_downbeat_even_when_later_ones_are_irregular() -> None:
    raw = RawBeats(beats=_regular(16, 0.5), downbeats=(1.0, 3.0, 4.0, 5.0, 7.0))

    grid = build_beat_grid(raw, duration=10.0)

    assert grid.beats_per_bar == 4
    # first downbeat at beat index 2 -> two extrapolated beats before the first real beat
    assert [b.extrapolated for b in grid.beats[:3]] == [True, True, False]
    assert grid.beats[4].t == pytest.approx(1.0) and grid.beats[4].downbeat


def test_median_tempo_ignores_outlier_interval() -> None:
    times = [k * 0.5 for k in range(11)] + [7.0]  # ten 0.5 s intervals, one 2.0 s
    raw = RawBeats(beats=tuple(times), downbeats=())

    assert build_beat_grid(raw, duration=10.0).tempo_bpm_median == pytest.approx(120.0)


def test_extrapolation_uses_nearest_local_interval_on_a_ramp() -> None:
    # first interval 0.6 s, last interval 0.4 s; one pickup beat and a partial last bar
    times = (0.0, 0.6, 1.1, 1.55, 1.95, 2.3, 2.6, 2.85, 3.05, 3.2)
    raw = RawBeats(beats=times, downbeats=(0.6, 2.3))

    grid = build_beat_grid(raw, duration=10.0)

    assert [b.extrapolated for b in grid.beats[:3]] == [True, True, True]
    assert grid.beats[2].t == pytest.approx(-0.6)
    tail = [b for b in grid.beats if b.extrapolated and b.t > times[-1]]
    assert [b.t for b in tail] == pytest.approx([3.2 + 0.15 * k for k in range(1, len(tail) + 1)])
    assert len(tail) == len(grid.beats) - 3 - len(times)


def test_unsorted_beats_are_sorted() -> None:
    raw = RawBeats(beats=(1.5, 0.0, 1.0, 0.5, 2.0), downbeats=())

    grid = build_beat_grid(raw, duration=5.0)

    assert [b.t for b in grid.beats[:5]] == pytest.approx([0.0, 0.5, 1.0, 1.5, 2.0])


def test_downbeat_tolerance_accepts_jitter_and_rejects_far_times() -> None:
    beats = _regular(20, 1.0)
    on_beat = [k * 3 + 0.1 for k in range(6)]  # 3/4 downbeats, 0.1 s late (accepted)
    strays = [1.45, 4.45, 7.45]  # 0.45 s from the nearest beat (ignored)
    raw = RawBeats(beats=beats, downbeats=tuple(sorted(on_beat + strays)))

    grid = build_beat_grid(raw, duration=30.0)

    assert grid.beats_per_bar == 3


def test_downbeat_before_its_beat_maps_to_that_beat() -> None:
    beats = _regular(14, 1.0)
    raw = RawBeats(beats=beats, downbeats=(1.9, 5.9, 9.9))  # slightly early, beats 2, 6, 10

    grid = build_beat_grid(raw, duration=30.0)

    assert grid.beats_per_bar == 4
    assert [b.extrapolated for b in grid.beats[:3]] == [True, True, False]
    assert grid.beats[4].t == pytest.approx(2.0) and grid.beats[4].downbeat


def test_detect_beats_averages_stereo_channels(
    fake_tracker: type[_FakeTracker], tmp_path: Path
) -> None:
    song = tmp_path / "song"
    left = np.full(SR // 4, 0.4, dtype=np.float32)
    write_flac(song / "audio" / "mix.flac", np.stack([left, np.zeros_like(left)], axis=1), SR)

    detect_beats(song)

    np.testing.assert_allclose(fake_tracker.record["audio"], 0.2, atol=1e-3)


def test_detect_beats_write_is_atomic(
    fake_tracker: type[_FakeTracker], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    song = _make_mix_song(tmp_path)
    detect_beats(song)
    original = (song / "analysis" / "beats.json").read_text(encoding="utf-8")
    _FakeTracker.beats = _regular(5, 0.25)

    def fail_replace(src: Any, dst: Any) -> None:
        raise OSError("simulated crash before rename")

    monkeypatch.setattr("tabstudio.stages.os.replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        detect_beats(song)

    assert (song / "analysis" / "beats.json").read_text(encoding="utf-8") == original


def test_anchor_is_first_not_last_downbeat() -> None:
    # downbeat indices 1, 5, 9, 13, 14: spacing 4 dominates; first and last differ mod 4
    raw = RawBeats(beats=_regular(20, 0.5), downbeats=(0.5, 2.5, 4.5, 6.5, 7.0))

    grid = build_beat_grid(raw, duration=20.0)

    assert grid.beats_per_bar == 4
    assert [b.extrapolated for b in grid.beats[:4]] == [True, True, True, False]
    assert grid.beats[3].t == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("prev_step", "next_step", "offset"),
    [(0.2, 1.0, 0.15), (1.0, 0.2, -0.15)],
)
def test_downbeat_tolerance_uses_mean_of_neighbouring_intervals(
    prev_step: float, next_step: float, offset: float
) -> None:
    steps = [1.0] * 28
    steps[4], steps[5] = prev_step, next_step  # beat 5 sits between these two intervals
    beats = (0.0, *np.cumsum(steps).tolist())
    # Downbeat at beat 5 is off by 0.15 s: inside 0.4 * mean(0.6) = 0.24, outside 0.4 * 0.2.
    # The remaining downbeats are exact: 7, 11, 15, 19, 23 -> bpb 4, spacing 2 at the start.
    downbeats = (beats[5] + offset, *(beats[i] for i in (7, 11, 15, 19, 23)))
    raw = RawBeats(beats=tuple(beats), downbeats=downbeats)

    grid = build_beat_grid(raw, duration=60.0)

    # anchor 5 accepted -> 3 beats before measure 0 (anchor 7 would give only 1)
    assert grid.beats_per_bar == 4
    assert [b.extrapolated for b in grid.beats[:4]] == [True, True, True, False]


# Grid plausibility and the constant-tempo fallback


def test_regular_grid_is_plausible() -> None:
    raw = RawBeats(beats=_regular(100, 0.5), downbeats=())

    assert is_grid_plausible(raw, 50.0, onsets=[1.0, 20.0, 49.0])


def test_sparse_irregular_grid_is_not_plausible() -> None:
    intervals = [1.0, 4.0, 1.5, 2.0, 3.5, 1.2, 2.5, 1.0, 3.0, 2.0]
    times = tuple(float(sum(intervals[:k])) for k in range(len(intervals) + 1))

    assert not is_grid_plausible(RawBeats(beats=times, downbeats=()), 48.0)


def test_slow_grid_with_a_median_interval_over_1_2_seconds_is_not_plausible() -> None:
    assert not is_grid_plausible(RawBeats(beats=_regular(40, 1.3), downbeats=()), 52.0)


def test_grid_with_few_beats_per_second_of_audio_is_not_plausible() -> None:
    assert not is_grid_plausible(RawBeats(beats=_regular(10, 0.5), downbeats=()), 60.0)


def test_irregular_intervals_make_a_grid_implausible() -> None:
    steps = [0.5, 0.5, 1.0, 0.5, 0.25, 0.5, 1.0, 0.25] * 6
    times = tuple(float(sum(steps[:k])) for k in range(len(steps) + 1))

    assert not is_grid_plausible(RawBeats(beats=times, downbeats=()), times[-1])


def test_onsets_outside_the_beat_span_make_a_grid_implausible() -> None:
    raw = RawBeats(beats=_regular(40, 0.5, start=30.0), downbeats=())

    assert not is_grid_plausible(raw, 60.0, onsets=[1.0, 5.0, 10.0, 31.0])


def test_too_few_beats_are_not_plausible() -> None:
    assert not is_grid_plausible(RawBeats(beats=(1.0, 1.5), downbeats=()), 3.0)


def test_constant_tempo_beats_follow_the_onsets() -> None:
    period = 0.75
    onsets = [2.0 + k * period for k in range(12)]

    raw = constant_tempo_beats(onsets, 20.0)

    steps = np.diff(raw.beats)
    assert np.allclose(steps, steps[0])
    assert 60.0 <= 60.0 / steps[0] <= 120.0
    assert raw.beats[0] <= onsets[0] + 0.1
    assert onsets[0] - raw.beats[0] < 0.5 * steps[0] + 1e-6
    assert raw.beats[-1] <= 20.0
    assert raw.downbeats == raw.beats[::4]


def test_constant_tempo_beats_without_onsets_use_the_default_tempo() -> None:
    raw = constant_tempo_beats([], 10.0)

    assert 60.0 / (raw.beats[1] - raw.beats[0]) == pytest.approx(90.0)
    assert raw.beats[0] == pytest.approx(0.0)


def test_constant_tempo_beats_reject_a_non_positive_duration() -> None:
    with pytest.raises(ValueError, match="duration"):
        constant_tempo_beats([1.0], 0.0)


def test_fallback_grid_builds_a_valid_beat_grid_for_free_tempo_notes() -> None:
    onsets = [0.9, 1.95, 3.57, 5.69, 7.76, 9.97, 11.65, 13.29, 14.77, 17.1, 19.0, 20.9]
    bad = RawBeats(beats=(1.0, 3.0, 5.0, 9.0), downbeats=())

    grid = build_beat_grid(plausible_beats(bad, 48.0, onsets), 48.0)

    assert grid.beats_per_bar == 4
    assert len(grid.beats) % 4 == 0
    assert grid.beats[-1].t >= 47.0 - 1.0


def test_plausible_beats_returns_a_good_grid_unchanged() -> None:
    raw = RawBeats(beats=_regular(100, 0.5), downbeats=_regular(25, 2.0))

    assert plausible_beats(raw, 50.0, [1.0, 2.0]) is raw
