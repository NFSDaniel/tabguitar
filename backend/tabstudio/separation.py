"""Source separation of a canonical mix into guitar, vocals, bass, drums and rest stems.

The offline htdemucs_6s model is run on CPU by calling ``demucs.apply.apply_model``
directly. For an 8 GB machine the memory use is kept low: the model splits the
track into 7.8 s segments and processes them one after another (``num_workers=0``),
and each stem is exposed as a float32 numpy view of the single output tensor, which
is then released. Output files are written atomically by ``audio_io.write_flac``.
"""

from __future__ import annotations

import contextlib
import logging
import os
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

from tabstudio.audio_io import read_audio, write_flac
from tabstudio.models import load_demucs

_LOGGER = logging.getLogger(__name__)

_MODEL_SOURCES = ("guitar", "vocals", "bass", "drums", "other", "piano")
_OUTPUT_PATHS: dict[str, str] = {
    "guitar": "stems/guitar.flac",
    "vocals": "stems/vocals.flac",
    "bass": "stems/bass.flac",
    "drums": "stems/drums.flac",
    "rest": "stems/rest.flac",
    "other": "analysis/other.flac",
}


def separate(
    mix_path: Path,
    song_dir: Path,
    *,
    progress: Callable[[float], None] | None = None,
    threads: int | None = None,
    shifts: int = 1,
    overlap: float = 0.25,
) -> dict[str, Path]:
    """Separate ``mix_path`` into stems written under ``song_dir`` and return their paths.

    Writes ``stems/guitar.flac``, ``stems/vocals.flac``, ``stems/bass.flac``,
    ``stems/drums.flac``, ``stems/rest.flac`` (piano plus other) and
    ``analysis/other.flac``. If the peak of the written tracks exceeds 1.0, all of
    them are scaled by the same factor. ``progress`` receives fractions in [0, 1]
    and finally exactly 1.0 after the files are written.

    Raises:
        FileNotFoundError: If ``mix_path`` does not exist.
        ModelMissingError: If the Demucs model files are not available offline.
        ValueError: If the mix sample rate differs from the model's, or the model
            lacks a required source, or ``threads`` is below 1.
    """
    import torch

    if threads is not None and threads < 1:
        raise ValueError(f"threads must be at least 1, got {threads}")
    audio, sample_rate = read_audio(mix_path)
    model = load_demucs()
    if sample_rate != model.samplerate:
        raise ValueError(
            f"Mix sample rate {sample_rate} differs from the model rate {model.samplerate}"
        )

    torch.set_num_threads(threads or max(1, _physical_cores() - 1))
    stems = _run_model(model, audio, shifts=shifts, overlap=overlap, progress=progress)

    tracks = {
        "guitar": stems["guitar"],
        "vocals": stems["vocals"],
        "bass": stems["bass"],
        "drums": stems["drums"],
        "rest": stems["piano"] + stems["other"],
        "other": stems["other"],
    }
    del stems
    tracks, factor = _normalize_peaks(tracks)
    if factor < 1.0:
        _LOGGER.info("scaled all stems by %.4f to avoid clipping", factor)

    root = Path(song_dir).resolve()
    outputs: dict[str, Path] = {}
    for name, relative in _OUTPUT_PATHS.items():
        target = root / relative
        write_flac(target, tracks[name], sample_rate)
        outputs[name] = target

    if progress is not None:
        progress(1.0)
    return outputs


def _physical_cores() -> int:
    """Return an estimate of the number of physical CPU cores.

    ``os.cpu_count`` counts logical processors, which is about twice the physical
    count on SMT (hyper-threaded) CPUs, so half of it is used as a heuristic.
    """
    return max(1, (os.cpu_count() or 2) // 2)


def _normalize_peaks(tracks: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], float]:
    """Scale all tracks by one common factor so that no sample exceeds 1.0 in magnitude.

    Returns the tracks unchanged with factor 1.0 when the peak is at most 1.0;
    otherwise returns float32 copies scaled by ``1 / peak`` and that factor.
    """
    peak = max(
        (float(np.max(np.abs(array))) for array in tracks.values() if array.size), default=0.0
    )
    if peak <= 1.0:
        return tracks, 1.0
    factor = 1.0 / peak
    scaled = {
        name: (array * np.float32(factor)).astype(np.float32) for name, array in tracks.items()
    }
    return scaled, factor


def _run_model(
    model: Any,
    audio: np.ndarray,
    *,
    shifts: int,
    overlap: float,
    progress: Callable[[float], None] | None,
) -> dict[str, np.ndarray]:
    """Run Demucs on ``audio`` (frames, 2) and return float32 arrays for the model sources.

    The mix is normalized the same way demucs does and the output is denormalized.
    Each returned array is a view of the single output tensor, so no extra copies of
    the stems are made; the tensor is released once this function returns.
    """
    import demucs.apply as demucs_apply
    import torch

    names = list(model.sources)
    missing = [name for name in _MODEL_SOURCES if name not in names]
    if missing:
        raise ValueError(f"Demucs model lacks required sources: {missing}")

    mix = torch.from_numpy(np.ascontiguousarray(audio.T))
    ref = mix.mean(0)
    mean = float(ref.mean())
    std = float(ref.std()) or 1.0
    mix = (mix - mean) / std

    adapter = _progress_adapter(progress, shifts) if progress is not None else None
    with torch.inference_mode(), contextlib.ExitStack() as stack:
        if adapter is not None:
            stack.enter_context(adapter)
        sources = demucs_apply.apply_model(
            model,
            mix[None],
            shifts=shifts,
            split=True,
            overlap=overlap,
            progress=progress is not None,
            device="cpu",
            num_workers=0,
        )[0]
        if sources.shape[-1] != audio.shape[0]:
            raise RuntimeError(
                f"Model returned {sources.shape[-1]} frames for {audio.shape[0]} input frames"
            )
        sources.mul_(std).add_(mean)
        stems = {name: sources[names.index(name)].numpy().T for name in _MODEL_SOURCES}
        del sources
    return stems


@contextlib.contextmanager
def _progress_adapter(callback: Callable[[float], None], shifts: int) -> Iterator[None]:
    """Route demucs' tqdm progress bar to ``callback`` as overall fractions.

    While active, the ``tqdm`` attribute of ``demucs.apply`` is replaced by a shim.
    The original attribute is restored in a ``finally`` block, also on errors.
    """
    import demucs.apply as demucs_apply

    original = demucs_apply.tqdm
    demucs_apply.tqdm = _TqdmShim(callback, max(1, shifts))
    try:
        yield
    finally:
        demucs_apply.tqdm = original


class _TqdmShim:
    """Stand-in for the ``tqdm`` module that reports progress as overall fractions.

    Each call to ``tqdm`` is one shift pass; with ``shifts`` passes, pass ``k`` covers
    the range ``[k / shifts, (k + 1) / shifts]``. Reports are clamped to [0, 1] and
    never decrease.
    """

    def __init__(self, callback: Callable[[float], None], shifts: int) -> None:
        """Store the callback and the number of shift passes used as denominator."""
        self._callback = callback
        self._shifts = shifts
        self._calls = 0
        self._last = 0.0

    def tqdm(self, iterable: Iterable[Any], **_kwargs: Any) -> Iterator[Any]:
        """Return an iterator over ``iterable`` that reports progress after each item."""
        shift_index = self._calls
        self._calls += 1
        return self._iterate(list(iterable), shift_index)

    def _iterate(self, items: list[Any], shift_index: int) -> Iterator[Any]:
        """Yield items; progress is reported when the consumer asks for the next item."""
        total = len(items)
        for index, item in enumerate(items):
            yield item
            self._report((shift_index + (index + 1) / total) / self._shifts)

    def _report(self, raw_fraction: float) -> None:
        """Clamp the fraction, keep it non-decreasing and pass it to the callback."""
        fraction = max(min(raw_fraction, 1.0), 0.0, self._last)
        self._last = fraction
        self._callback(fraction)
