"""Tests for tabstudio.separation: peak normalization, progress adapter and the separate pipeline.

Fast tests replace the Demucs model and ``apply_model`` with deterministic fakes. The
slow test runs the real htdemucs_6s model on a short synthetic mix.
"""

from __future__ import annotations

import itertools
import logging
from pathlib import Path
from typing import Any

import demucs.apply as demucs_apply
import numpy as np
import pytest
import torch
from tabstudio import separation
from tabstudio.audio_io import read_audio, write_flac
from tabstudio.separation import (
    _normalize_peaks,
    _physical_cores,
    _progress_adapter,
    separate,
)
from tests.support.synth import render

SR = 44100
MODEL_SOURCES = ["drums", "bass", "other", "vocals", "guitar", "piano"]
GAINS = {"drums": 0.2, "bass": 0.1, "other": 0.3, "vocals": 0.15, "guitar": 0.25, "piano": 0.6}
OUTPUT_NAMES = ["guitar", "vocals", "bass", "drums", "rest", "other"]


class _FakeModel:
    """Minimal stand-in for the htdemucs_6s model."""

    def __init__(self, samplerate: int = SR) -> None:
        self.sources = list(MODEL_SOURCES)
        self.samplerate = samplerate


def _install_fakes(
    monkeypatch: pytest.MonkeyPatch,
    gains: dict[str, float],
    *,
    samplerate: int = SR,
    record: list[dict[str, Any]] | None = None,
) -> None:
    """Patch load_demucs and apply_model so each source equals gain * mix (normalized space)."""

    def fake_load() -> _FakeModel:
        return _FakeModel(samplerate)

    def fake_apply(
        model: Any,
        mix: torch.Tensor,
        *,
        shifts: int,
        split: bool,
        overlap: float,
        progress: bool,
        device: str,
        num_workers: int,
    ) -> torch.Tensor:
        if record is not None:
            record.append(
                {
                    "shifts": shifts,
                    "progress": progress,
                    "device": device,
                    "overlap": overlap,
                    "num_workers": num_workers,
                    "split": split,
                }
            )
        if progress:
            for _ in demucs_apply.tqdm.tqdm(list(range(4))):
                pass
        scale = torch.tensor([gains[name] for name in model.sources], dtype=torch.float32)
        return (mix[0] * scale.view(-1, 1, 1))[None]

    monkeypatch.setattr(separation, "load_demucs", fake_load)
    monkeypatch.setattr(demucs_apply, "apply_model", fake_apply)


def _write_mix(path: Path, frames: int, peak: float = 0.7, seed: int = 0) -> np.ndarray:
    """Write a stereo noise mix with the given peak and return the float32 samples read back."""
    rng = np.random.default_rng(seed)
    raw = rng.uniform(-1.0, 1.0, size=(frames, 2))
    data = (raw / np.max(np.abs(raw)) * peak).astype(np.float32)
    write_flac(path, data, SR)
    samples, _ = read_audio(path)
    return samples


def _expected_tracks(samples: np.ndarray, gains: dict[str, float]) -> dict[str, np.ndarray]:
    """Return the unscaled output tracks the fake model should produce for ``samples``."""
    mean = float(samples.mean(axis=1).mean())

    def source(name: str) -> np.ndarray:
        return gains[name] * (samples - mean) + mean

    return {
        "guitar": source("guitar"),
        "vocals": source("vocals"),
        "bass": source("bass"),
        "drums": source("drums"),
        "rest": source("piano") + source("other"),
        "other": source("other"),
    }


def test_normalize_peaks_no_op_when_peak_at_most_one() -> None:
    tracks = {"a": np.array([[0.5, -1.0]], dtype=np.float32), "b": np.zeros((1, 2), np.float32)}
    out, factor = _normalize_peaks(tracks)
    assert factor == 1.0
    assert out is tracks


def test_normalize_peaks_scales_all_tracks_by_same_factor() -> None:
    tracks = {
        "loud": np.array([[2.0, -1.0], [0.5, 0.25]], dtype=np.float32),
        "quiet": np.array([[0.4, -0.2], [0.1, 0.0]], dtype=np.float32),
    }
    out, factor = _normalize_peaks(tracks)
    assert factor == pytest.approx(0.5)
    assert np.max(np.abs(out["loud"])) == pytest.approx(1.0)
    for name, track in tracks.items():
        assert out[name].dtype == np.float32
        np.testing.assert_allclose(out[name], track * 0.5, rtol=1e-6)
    np.testing.assert_allclose(
        out["quiet"] / out["loud"][0, 0], tracks["quiet"] / tracks["loud"][0, 0], rtol=1e-6
    )


def test_physical_cores_is_at_least_one() -> None:
    assert _physical_cores() >= 1


def test_progress_adapter_single_pass_reports_fractions() -> None:
    values: list[float] = []
    with _progress_adapter(values.append, 1):
        for _ in demucs_apply.tqdm.tqdm(list(range(5))):
            pass
    assert values == pytest.approx([0.2, 0.4, 0.6, 0.8, 1.0])


def test_progress_adapter_two_shift_passes_cover_full_range() -> None:
    values: list[float] = []
    with _progress_adapter(values.append, 2):
        for _ in demucs_apply.tqdm.tqdm(list(range(5))):
            pass
        for _ in demucs_apply.tqdm.tqdm(list(range(5))):
            pass
    assert values == pytest.approx([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    assert all(a <= b for a, b in itertools.pairwise(values))


def test_progress_adapter_restores_tqdm_after_exit_and_error() -> None:
    original = demucs_apply.tqdm
    with _progress_adapter(lambda _: None, 1):
        assert demucs_apply.tqdm is not original
    assert demucs_apply.tqdm is original

    with pytest.raises(RuntimeError, match="boom"), _progress_adapter(lambda _: None, 1):
        raise RuntimeError("boom")
    assert demucs_apply.tqdm is original


def test_separate_writes_all_outputs_with_expected_content(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    frames = 3 * SR + 77
    samples = _write_mix(tmp_path / "audio" / "mix.flac", frames)
    record: list[dict[str, Any]] = []
    _install_fakes(monkeypatch, GAINS, record=record)
    threads_seen: list[int] = []
    monkeypatch.setattr(torch, "set_num_threads", threads_seen.append)

    progress_values: list[float] = []
    outputs = separate(
        tmp_path / "audio" / "mix.flac",
        tmp_path / "song",
        progress=progress_values.append,
        threads=3,
    )

    assert set(outputs) == set(OUTPUT_NAMES)
    assert all(path.is_absolute() and path.is_file() for path in outputs.values())
    assert outputs["other"] == (tmp_path / "song" / "analysis" / "other.flac").resolve()
    assert threads_seen == [3]
    assert record == [
        {
            "shifts": 1,
            "progress": True,
            "device": "cpu",
            "overlap": 0.25,
            "num_workers": 0,
            "split": True,
        }
    ]
    song = (tmp_path / "song").resolve()
    for name, rel in {
        "guitar": "stems/guitar.flac",
        "vocals": "stems/vocals.flac",
        "bass": "stems/bass.flac",
        "drums": "stems/drums.flac",
        "rest": "stems/rest.flac",
        "other": "analysis/other.flac",
    }.items():
        assert outputs[name] == song / rel

    expected = _expected_tracks(samples, GAINS)
    for name in OUTPUT_NAMES:
        written, _ = read_audio(outputs[name])
        assert written.shape == (frames, 2)
        np.testing.assert_allclose(written, expected[name], atol=1e-5)

    assert progress_values[-1] == 1.0
    assert all(a <= b for a, b in itertools.pairwise(progress_values))


def test_separate_forwards_shifts_overlap_and_default_threads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _write_mix(tmp_path / "mix.flac", SR)
    record: list[dict[str, Any]] = []
    _install_fakes(monkeypatch, GAINS, record=record)
    threads_seen: list[int] = []
    monkeypatch.setattr(torch, "set_num_threads", threads_seen.append)
    inference_flags: list[bool] = []
    original = demucs_apply.apply_model

    def spy(*args: Any, **kwargs: Any) -> torch.Tensor:
        inference_flags.append(torch.is_inference_mode_enabled())
        return original(*args, **kwargs)

    monkeypatch.setattr(demucs_apply, "apply_model", spy)
    values: list[float] = []
    separate(
        tmp_path / "mix.flac", tmp_path / "song", progress=values.append, shifts=2, overlap=0.5
    )

    assert record[0]["shifts"] == 2
    assert record[0]["overlap"] == 0.5
    assert threads_seen == [max(1, _physical_cores() - 1)]
    assert inference_flags == [True]
    assert values[-1] == 1.0
    assert all(a <= b for a, b in itertools.pairwise(values))


def test_separate_scales_all_outputs_by_one_shared_factor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    gains = {**GAINS, "guitar": 3.0}
    samples = _write_mix(tmp_path / "mix.flac", 2 * SR)
    _install_fakes(monkeypatch, gains)
    monkeypatch.setattr(torch, "set_num_threads", lambda _n: None)

    expected = _expected_tracks(samples, gains)
    peak = max(float(np.max(np.abs(track))) for track in expected.values())
    assert peak > 1.0
    factor = 1.0 / peak

    caplog.set_level(logging.INFO, logger="tabstudio.separation")
    outputs = separate(tmp_path / "mix.flac", tmp_path / "song")

    for name in OUTPUT_NAMES:
        written, _ = read_audio(outputs[name])
        assert np.max(np.abs(written)) <= 1.0
        np.testing.assert_allclose(written, expected[name] * factor, atol=1e-5)
    assert any("scaled all stems" in record.getMessage() for record in caplog.records)


def test_separate_rejects_sample_rate_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _write_mix(tmp_path / "mix.flac", SR)
    _install_fakes(monkeypatch, GAINS, samplerate=48000)
    with pytest.raises(ValueError, match="sample rate"):
        separate(tmp_path / "mix.flac", tmp_path / "song")


def test_separate_rejects_non_positive_threads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _write_mix(tmp_path / "mix.flac", SR)
    _install_fakes(monkeypatch, GAINS)
    with pytest.raises(ValueError, match="threads"):
        separate(tmp_path / "mix.flac", tmp_path / "song", threads=0)


@pytest.mark.slow
def test_separate_real_model_on_synthetic_mix(tmp_path: Path) -> None:
    spec: dict[str, Any] = {
        "start_bpm": 120.0,
        "end_bpm": 120.0,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": 3,
        "notes": [(0, 0, 4, 60), (0, 8, 4, 64), (1, 0, 8, 67), (2, 0, 4, 72)],
        "distortion": 0.0,
    }
    stems, _ = render(spec, SR)
    mix = stems["guitar"].astype(np.float64) + stems["drums"].astype(np.float64)
    mix = (mix / np.max(np.abs(mix)) * 0.7).astype(np.float32)
    mix_path = tmp_path / "audio" / "mix.flac"
    write_flac(mix_path, np.stack([mix, mix], axis=1), SR)
    input_samples, _ = read_audio(mix_path)

    progress_values: list[float] = []
    outputs = separate(mix_path, tmp_path / "song", progress=progress_values.append)

    assert set(outputs) == set(OUTPUT_NAMES)
    frames = input_samples.shape[0]
    decoded: dict[str, np.ndarray] = {}
    for name in OUTPUT_NAMES:
        assert outputs[name].is_file()
        decoded[name], _ = read_audio(outputs[name])
        assert decoded[name].shape[0] == frames

    summed = sum(decoded[name] for name in ["guitar", "vocals", "bass", "drums", "rest"])
    correlation = np.corrcoef(summed.mean(axis=1), input_samples.mean(axis=1))[0, 1]
    assert correlation > 0.9

    assert progress_values, "progress was never reported"
    assert all(a <= b for a, b in itertools.pairwise(progress_values))
    assert progress_values[-1] == 1.0
