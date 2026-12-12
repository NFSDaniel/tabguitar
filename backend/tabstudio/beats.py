"""Beat tracking with the offline beat_this model and the measure grid built from it.

``detect_beats`` runs beat_this on the mix or the drum stem and stores the raw beat
and downbeat times in ``analysis/beats.json``. ``build_beat_grid`` is pure: it turns
the raw times into a complete beat list with whole measures, adding extrapolated
beats for a pickup measure at the start and for the last measure at the end.
beat_this is imported inside ``detect_beats`` so that importing this module stays cheap.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

import numpy as np

from tabstudio.audio_io import read_audio
from tabstudio.models import ModelMissingError
from tabstudio.paths import models_dir
from tabstudio.song_model import Beat
from tabstudio.stages import StageStore

BeatSource = Literal["mix", "drums"]

STAGE_VERSION = 1
BEATS_FORMAT_VERSION = 1
DEFAULT_BEATS_PER_BAR = 4
DOWNBEAT_TOLERANCE = 0.4

_ALLOWED_BEATS_PER_BAR: tuple[int, int] = (3, 4)
_BEATS_SOURCES: tuple[str, ...] = get_args(BeatSource)
_MIX_STEM = Path("audio") / "mix.flac"
_DRUMS_STEM = Path("stems") / "drums.flac"
_BEATS_RAW = Path("analysis") / "beats.json"
_BEAT_CHECKPOINT = Path("beat_this") / "final0.ckpt"


@dataclass(frozen=True)
class RawBeats:
    """Raw beat and downbeat times in seconds, as returned by the tracker."""

    beats: tuple[float, ...]
    downbeats: tuple[float, ...]


@dataclass(frozen=True)
class BeatGrid:
    """Complete beat list with whole measures and the median tempo of the real beats."""

    beats_per_bar: int
    beats: tuple[Beat, ...]
    tempo_bpm_median: float


def detect_beats(song_dir: Path, *, source: BeatSource = "mix") -> RawBeats:
    """Track beats and downbeats of ``song_dir`` with beat_this and store them as JSON.

    The mix (``audio/mix.flac``) or the drum stem (``stems/drums.flac``) is mixed to
    mono and passed to the tracker on CPU. The result is written atomically to
    ``analysis/beats.json`` and returned.

    Raises:
        ValueError: If ``source`` is unknown.
        ModelMissingError: If the beat_this checkpoint is not in the models directory.
        FileNotFoundError: If the audio file for ``source`` is missing.
    """
    if source not in _BEATS_SOURCES:
        raise ValueError(f"source must be one of {_BEATS_SOURCES}, got {source!r}")
    song = Path(song_dir)
    checkpoint = _beat_checkpoint()
    stem = song / (_MIX_STEM if source == "mix" else _DRUMS_STEM)
    audio, sample_rate = read_audio(stem)
    mono = audio.mean(axis=1).astype(np.float32)

    import torch
    from beat_this.inference import Audio2Beats

    tracker = Audio2Beats(str(checkpoint), "cpu", dbn=False)
    with torch.inference_mode():
        beats, downbeats = tracker(mono, sample_rate)
    raw = RawBeats(beats=_to_float_tuple(beats), downbeats=_to_float_tuple(downbeats))
    payload = {
        "format_version": BEATS_FORMAT_VERSION,
        "source": source,
        "beats": list(raw.beats),
        "downbeats": list(raw.downbeats),
    }
    StageStore(song).atomic_write_json(song / _BEATS_RAW, payload)
    return raw


def load_beats_raw(song_dir: Path) -> RawBeats:
    """Load the raw beats written by ``detect_beats`` from ``analysis/beats.json``.

    Raises:
        FileNotFoundError: If the beats file does not exist.
        ValueError: If the file has an unsupported format version or malformed content.
    """
    payload: Any = json.loads((Path(song_dir) / _BEATS_RAW).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("format_version") != BEATS_FORMAT_VERSION:
        raise ValueError(f"Unsupported beats.json format in {song_dir}")
    try:
        beats = payload["beats"]
        downbeats = payload["downbeats"]
        if not isinstance(beats, list) or not isinstance(downbeats, list):
            raise TypeError("beats and downbeats must be lists")
        return RawBeats(
            beats=tuple(float(value) for value in beats),
            downbeats=tuple(float(value) for value in downbeats),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Malformed beats.json in {song_dir}") from exc


def build_beat_grid(raw: RawBeats, duration: float) -> BeatGrid:
    """Build a whole-measure beat grid from raw beats and downbeats.

    The real beats are sorted and de-duplicated. Each downbeat is mapped to the nearest
    real beat, and downbeats farther than ``DOWNBEAT_TOLERANCE`` local beat intervals
    from any beat are ignored. The meter is the most frequent downbeat spacing when it
    is 3 or 4 beats and clearly dominant, otherwise 4/4. Measure 0 starts at a whole
    number of bars before the first downbeat, so a pickup gets extrapolated beats
    before it. The last measure is completed with extrapolated beats. Beats are grouped
    by position: every index divisible by ``beats_per_bar`` is a downbeat.

    Raises:
        ValueError: If ``duration`` is not positive, fewer than two distinct finite
            beats are given, or the beat times are not finite.
    """
    if not duration > 0:
        raise ValueError(f"duration must be positive, got {duration}")
    real = _clean_beats(raw.beats)
    intervals = np.diff(real)
    downbeat_indices = _map_downbeats(real, intervals, raw.downbeats)
    beats_per_bar = _choose_beats_per_bar(downbeat_indices)

    anchor = downbeat_indices[0] if downbeat_indices else 0
    before_count = (-anchor) % beats_per_bar
    first_step = float(intervals[0])
    last_step = float(intervals[-1])

    times = [float(real[0]) - k * first_step for k in range(before_count, 0, -1)]
    flags = [True] * before_count
    times += [float(t) for t in real]
    flags += [False] * real.size
    after_count = (-len(times)) % beats_per_bar
    times += [float(real[-1]) + k * last_step for k in range(1, after_count + 1)]
    flags += [True] * after_count

    beats = tuple(
        Beat(t=time, downbeat=index % beats_per_bar == 0, extrapolated=is_extrapolated)
        for index, (time, is_extrapolated) in enumerate(zip(times, flags, strict=True))
    )
    tempo = 60.0 / float(np.median(intervals))
    return BeatGrid(beats_per_bar=beats_per_bar, beats=beats, tempo_bpm_median=tempo)


def _beat_checkpoint() -> Path:
    """Return the beat_this checkpoint path.

    Raises:
        ModelMissingError: If the checkpoint is not in the models directory.
    """
    checkpoint = models_dir() / _BEAT_CHECKPOINT
    if not checkpoint.is_file():
        raise ModelMissingError(f"Model file missing: {checkpoint} - run scripts/fetch_models.py")
    return checkpoint


def _to_float_tuple(values: Any) -> tuple[float, ...]:
    """Convert a sequence or array of times to a tuple of Python floats."""
    return tuple(float(value) for value in np.asarray(values, dtype=np.float64).ravel())


def _clean_beats(values: Iterable[float]) -> np.ndarray:
    """Return the sorted, strictly increasing beat times.

    Raises:
        ValueError: If fewer than two distinct beats remain or a time is not finite.
    """
    array = np.asarray(tuple(values), dtype=np.float64)
    if not np.all(np.isfinite(array)):
        raise ValueError("Beat times must be finite")
    ordered = np.sort(array)
    keep = np.ones(ordered.size, dtype=bool)
    keep[1:] = np.diff(ordered) > 0
    unique = ordered[keep]
    if unique.size < 2:
        raise ValueError("At least two distinct beats are required to build a grid")
    return unique


def _map_downbeats(
    real: np.ndarray, intervals: np.ndarray, downbeats: Iterable[float]
) -> list[int]:
    """Return the sorted, unique indices of real beats that the usable downbeats map to."""
    times = np.asarray(tuple(downbeats), dtype=np.float64)
    times = times[np.isfinite(times)]
    if times.size == 0:
        return []
    count = real.size
    right = np.clip(np.searchsorted(real, times), 0, count - 1)
    left = np.clip(right - 1, 0, count - 1)
    nearest = np.where(np.abs(times - real[left]) <= np.abs(real[right] - times), left, right)
    local = np.array(
        [
            float(np.mean([intervals[k] for k in (i - 1, i) if 0 <= k < count - 1]))
            for i in range(count)
        ]
    )
    distance = np.abs(times - real[nearest])
    usable = distance <= DOWNBEAT_TOLERANCE * local[nearest]
    return sorted({int(index) for index in nearest[usable]})


def _choose_beats_per_bar(downbeat_indices: list[int]) -> int:
    """Return 3 or 4 from the spacing of downbeats, defaulting to 4 when unclear."""
    if len(downbeat_indices) < 2:
        return DEFAULT_BEATS_PER_BAR
    spacings = Counter(b - a for a, b in itertools.pairwise(downbeat_indices))
    total = sum(spacings.values())
    top = max(spacings.values())
    winners = [value for value, count in spacings.items() if count == top]
    if len(winners) != 1:
        return DEFAULT_BEATS_PER_BAR
    value = winners[0]
    if value not in _ALLOWED_BEATS_PER_BAR or 2 * top < total:
        return DEFAULT_BEATS_PER_BAR
    return value
