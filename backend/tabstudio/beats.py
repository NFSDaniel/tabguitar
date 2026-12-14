"""Beat tracking with the offline beat_this model and the measure grid built from it.

``detect_beats`` runs beat_this on the mix or the drum stem and stores the raw beat
and downbeat times in ``analysis/beats.json``. ``build_beat_grid`` is pure: it turns
the raw times into a complete beat list with whole measures, adding extrapolated
beats for a pickup measure at the start and for the last measure at the end.
``choose_beats`` is pure too: it scores the tracker grid, its half and double tempo versions,
a constant-tempo grid and an onset-autocorrelation grid against the note onsets and the chord
changes, and aligns the downbeat phase of the winner. beat_this is imported inside
``detect_beats`` so that importing this module stays cheap.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from collections.abc import Iterable, Sequence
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
BeatChoiceSource = Literal["tracker", "scaled", "constant", "onset"]

STAGE_VERSION = 1
BEATS_FORMAT_VERSION = 1
DEFAULT_BEATS_PER_BAR = 4
DOWNBEAT_TOLERANCE = 0.4
MAX_PLAUSIBLE_INTERVAL_SEC = 1.2
MIN_PLAUSIBLE_INTERVAL_SEC = 0.25
MIN_BEATS_PER_SEC = 0.6
MAX_IRREGULAR_FRACTION = 0.25
IRREGULAR_DEVIATION = 0.4
MAX_OUTSIDE_ONSET_FRACTION = 0.25
MAX_REGULAR_DEVIATION = 0.10
TEMPO_FACTORS: tuple[float, ...] = (0.5, 1.0, 2.0)
CANDIDATE_MIN_BPM = 30.0
CANDIDATE_MAX_BPM = 190.0
ONSET_FRAME_SEC = 0.005
ONSET_BUMP_SIGMA_SEC = 0.02
ONSET_MIN_COUNT = 8
ONSET_MIN_BPM = 40.0
ONSET_MAX_BPM = 240.0
_ONSET_OCTAVE_MARGIN = 0.10
_ONSET_PHASE_VARIANTS: tuple[float, ...] = (0.0, 0.5)
_ONSET_PHASE_TEMPO_TOLERANCE = 0.2
_DEGENERATE_SCORE = -1.0
FALLBACK_MIN_BPM = 60.0
FALLBACK_MAX_BPM = 140.0
FALLBACK_DEFAULT_BPM = 90.0
MIN_BEAT_FIT = 0.5
TEMPO_FIT_TOLERANCE = 0.01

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


def is_grid_plausible(raw: RawBeats, duration: float, onsets: Sequence[float] = ()) -> bool:
    """Return True if the tracker's beats look like a real, usable beat grid.

    A grid is implausible when it has fewer than four beats, fewer than
    ``MIN_BEATS_PER_SEC`` beats per second of audio, a median interval outside
    ``MIN_PLAUSIBLE_INTERVAL_SEC`` to ``MAX_PLAUSIBLE_INTERVAL_SEC``, more than
    ``MAX_IRREGULAR_FRACTION`` of its intervals deviating from the median by more than
    ``IRREGULAR_DEVIATION``, or when more than ``MAX_OUTSIDE_ONSET_FRACTION`` of the
    given note ``onsets`` fall outside the beat span (one median interval of slack).
    Music without drums or with a free tempo makes the tracker return such grids.
    """
    values = np.asarray(tuple(raw.beats), dtype=np.float64)
    values = np.unique(values[np.isfinite(values)])
    if values.size < 4 or not duration > 0:
        return False
    intervals = np.diff(values)
    median = float(np.median(intervals))
    if not MIN_PLAUSIBLE_INTERVAL_SEC <= median <= MAX_PLAUSIBLE_INTERVAL_SEC:
        return False
    if values.size / duration < MIN_BEATS_PER_SEC:
        return False
    irregular = np.abs(intervals - median) > IRREGULAR_DEVIATION * median
    if float(np.mean(irregular)) > MAX_IRREGULAR_FRACTION:
        return False
    if len(onsets) > 0:
        times = np.asarray(tuple(onsets), dtype=np.float64)
        outside = (times < values[0] - median) | (times > values[-1] + median)
        if float(np.mean(outside)) > MAX_OUTSIDE_ONSET_FRACTION:
            return False
    return True


def constant_tempo_beats(onsets: Sequence[float], duration: float) -> RawBeats:
    """Return a constant-tempo beat list for free-tempo music, starting at the song start.

    The tempo is the one in ``FALLBACK_MIN_BPM`` to ``FALLBACK_MAX_BPM`` (searched in
    half-BPM steps) whose beat grid the onsets fit best, measured by the length of the mean
    phase vector of the onsets modulo the beat period. When no tempo reaches a strong
    beat-level fit, the eighth-note grid is used instead, so a densely subdivided passage is
    not mistaken for a slower beat. Among near-equal fits the fastest tempo wins, which keeps
    the grid at the beat level instead of its half. With fewer than three onsets
    ``FALLBACK_DEFAULT_BPM`` is used. The first beat is at 0 s (the start of the audio) and
    every fourth beat is a downbeat.

    Raises:
        ValueError: If ``duration`` is not positive.
    """
    if not duration > 0:
        raise ValueError(f"duration must be positive, got {duration}")
    times = np.sort(np.asarray([t for t in onsets if np.isfinite(t) and 0 <= t <= duration]))
    bpm = FALLBACK_DEFAULT_BPM
    if times.size >= 3:
        candidates = np.arange(FALLBACK_MIN_BPM, FALLBACK_MAX_BPM + 0.25, 0.5)
        beat_fit = np.asarray(
            [
                abs(np.mean(np.exp(2j * np.pi * times / (60.0 / candidate))))
                for candidate in candidates
            ]
        )
        best = float(beat_fit.max())
        if best >= MIN_BEAT_FIT:
            bpm = float(
                max(c for c, fit in zip(candidates, beat_fit) if fit >= best - TEMPO_FIT_TOLERANCE)
            )
        else:
            eighth_fit = np.asarray(
                [
                    abs(np.mean(np.exp(2j * np.pi * times / (30.0 / candidate))))
                    for candidate in candidates
                ]
            )
            best = float(eighth_fit.max())
            bpm = float(
                max(
                    c for c, fit in zip(candidates, eighth_fit) if fit >= best - TEMPO_FIT_TOLERANCE
                )
            )
    period = 60.0 / bpm
    count = int(np.floor(duration / period + 1e-9)) + 1
    beats = tuple(k * period for k in range(max(count, 2)))
    return RawBeats(beats=beats, downbeats=beats[::4])


def plausible_beats(raw: RawBeats, duration: float, onsets: Sequence[float] = ()) -> RawBeats:
    """Return ``raw`` if it is a plausible grid, otherwise a constant-tempo grid from ``onsets``."""
    if is_grid_plausible(raw, duration, onsets):
        return raw
    return constant_tempo_beats(onsets, duration)


@dataclass(frozen=True)
class BeatChoiceParams:
    """Tuning knobs for choosing and aligning a beat grid against the music.

    Attributes:
        tempo_candidates: Factors applied to the tracked tempo before scoring (0.5 = half,
            1.0 = unchanged, 2.0 = double).
        onset_tolerance_sec: A beat and a note onset match within this distance.
        chord_tolerance_sec: A downbeat and a chord change match within this distance.
        onset_weight: Weight of the beat/onset F-measure in the score.
        chord_weight: Weight of the chord-change/downbeat share in the score.
        regularity_weight: Penalty weight of the share of irregular beat intervals.
        margin: A candidate grid must score higher than the tracker grid by more than this.
            The default is 0.20, the value ``--tune`` selected on the GuitarSet train half.
            A larger margin keeps a doubled grid from replacing a correct tracker on comp
            excerpts whose dense note onsets give it a large F-measure gain; 0.20 still
            allows the half-tempo and dotted-tempo fixes on solo excerpts. Tuning did not
            move the other knobs away from their defaults.
    """

    tempo_candidates: tuple[float, ...] = TEMPO_FACTORS
    onset_tolerance_sec: float = 0.06
    chord_tolerance_sec: float = 0.10
    onset_weight: float = 1.0
    chord_weight: float = 1.0
    regularity_weight: float = 0.5
    margin: float = 0.20


@dataclass(frozen=True)
class BeatChoice:
    """The beat grid chosen for one song and the reason behind it.

    Attributes:
        raw: The chosen grid, with its downbeats aligned to the chord changes.
        factor: Tempo factor applied to the source grid (0.5 or 2.0 for a rescaled candidate,
            1.0 otherwise).
        score: The ``score_beats`` value of the chosen grid.
        used_constant: True when the constant-tempo fallback grid was used (``source`` is
            ``"constant"`` then).
        source: Where the grid came from: the tracker itself (``"tracker"``), the tracker
            rescaled by ``factor`` (``"scaled"``), the constant-tempo fallback of
            ``constant_tempo_beats`` (``"constant"``) or the onset autocorrelation grid of
            ``onset_tempo_beats`` (``"onset"``).
    """

    raw: RawBeats
    factor: float
    score: float
    used_constant: bool
    source: BeatChoiceSource


def scaled_tempo(raw: RawBeats, factor: float) -> RawBeats:
    """Rescale a beat grid by ``factor``: 0.5 makes it slower, 2.0 faster, 1.0 keeps it.

    A factor of 0.5 keeps every second beat, so each beat lasts twice as long; 2.0 inserts a
    midpoint between every pair of beats; 1.0 returns ``raw`` unchanged. Downbeats are
    re-derived on the new grid every ``DEFAULT_BEATS_PER_BAR`` beats, starting at the beat
    nearest the first original downbeat (or the first beat), so they stay a subset of the beats
    with a usable measure length. No beat time is ever moved.

    Raises:
        ValueError: If ``factor`` is not one of ``TEMPO_FACTORS``.
    """
    if factor == 1.0:
        return raw
    if factor not in TEMPO_FACTORS:
        raise ValueError(f"factor must be one of {TEMPO_FACTORS}, got {factor!r}")
    times = _finite_sorted(raw.beats)
    if times.size < 2:
        return RawBeats(beats=_floats(times), downbeats=())
    if factor == 0.5:
        scaled = times[::2]
    else:
        midpoints = (times[:-1] + times[1:]) / 2.0
        scaled = np.empty(2 * times.size - 1, dtype=np.float64)
        scaled[0::2] = times
        scaled[1::2] = midpoints
    anchor = _anchor_time(raw.downbeats, times)
    return RawBeats(beats=_floats(scaled), downbeats=_downbeats_from_anchor(scaled, anchor))


def onset_tempo_beats(
    onsets: Sequence[float], duration: float, params: BeatChoiceParams | None = None
) -> RawBeats | None:
    """Estimate a beat grid from the note onsets alone, without the tracker.

    An onset-strength signal is built on a 5 ms grid by adding a Gaussian bump (sigma 20 ms) at
    every onset, and its autocorrelation is searched over the lags of 40 to 240 bpm. The
    strongest peak is refined with a parabola. Octave errors are handled on the autocorrelation
    itself: the peak period and its double and half are compared by their autocorrelation
    strength, and the fastest one within ``10%`` of the strongest is kept, which matches the
    tempo preference of ``constant_tempo_beats``. The chosen period gets the phase that
    maximises the share of onsets within ``onset_tolerance_sec``. The grid then has one beat per
    period from that phase, with a downbeat every fourth beat; ``choose_beats`` re-anchors the
    downbeats to the chord changes and scores the grid, its half and its double against the
    tracker.

    Args:
        onsets: Note onset times in seconds.
        duration: Length of the audio in seconds.
        params: Tuning knobs; defaults to ``BeatChoiceParams()``.

    Returns:
        The grid, or None when ``duration`` is not positive, fewer than ``ONSET_MIN_COUNT``
        finite onsets fall inside the audio, or fewer than two grid beats fit in it.
    """
    knobs = BeatChoiceParams() if params is None else params
    if not duration > 0:
        return None
    times = np.sort(
        np.asarray([t for t in onsets if np.isfinite(t) and 0.0 <= t <= duration], dtype=np.float64)
    )
    if times.size < ONSET_MIN_COUNT:
        return None
    autocorrelation = _onset_autocorrelation(_onset_strength(times, duration))
    if autocorrelation is None:
        return None
    period = _autocorrelation_period(autocorrelation)
    if period is None:
        return None

    octaves = [
        (candidate, _autocorrelation_strength(autocorrelation, candidate))
        for candidate in (period * 2.0, period, period / 2.0)
        if ONSET_MIN_BPM <= 60.0 / candidate <= ONSET_MAX_BPM
    ]
    if not octaves:
        return None
    strongest = max(strength for _, strength in octaves)
    for candidate, strength in sorted(octaves):
        if strength < strongest - _ONSET_OCTAVE_MARGIN * strongest:
            continue
        _, beats = _best_phase_grid(times, candidate, duration, knobs.onset_tolerance_sec)
        if len(beats) >= 2:
            return RawBeats(beats=beats, downbeats=beats[::DEFAULT_BEATS_PER_BAR])
    return None


def score_beats(
    beats: RawBeats,
    onsets: Sequence[float],
    chord_changes: Sequence[float],
    params: BeatChoiceParams,
) -> float:
    """Score a beat grid against note onsets and chord changes; higher is better.

    The score is the weighted mean of two shares: the F-measure between the beat times and the
    note ``onsets`` (precision = share of beats with an onset within ``onset_tolerance_sec``,
    recall = share of onsets with a beat within the same tolerance) and the share of
    ``chord_changes`` within ``chord_tolerance_sec`` of a downbeat. Without any chord change the
    onset term counts alone. The mean is reduced by ``regularity_weight`` times the share of
    beat intervals that deviate from the median interval by more than
    ``MAX_REGULAR_DEVIATION``.

    Degenerate input (fewer than two beats, no onsets, no finite times) returns a fixed low
    score instead of raising, so that callers can always compare candidates.
    """
    beat_times = _finite_sorted(beats.beats)
    onset_times = _finite_sorted(onsets)
    if beat_times.size < 2 or onset_times.size == 0:
        return _DEGENERATE_SCORE
    tolerance = params.onset_tolerance_sec
    precision = float(np.mean(_has_neighbour(beat_times, onset_times, tolerance)))
    recall = float(np.mean(_has_neighbour(onset_times, beat_times, tolerance)))
    total = precision + recall
    onset_score = 0.0 if total == 0.0 else 2.0 * precision * recall / total

    chord_times = _finite_sorted(chord_changes)
    downbeat_times = _finite_sorted(beats.downbeats)
    if chord_times.size and downbeat_times.size:
        chord_score = float(
            np.mean(_has_neighbour(chord_times, downbeat_times, params.chord_tolerance_sec))
        )
        weight = params.onset_weight + params.chord_weight
        if weight > 0:
            base = (params.onset_weight * onset_score + params.chord_weight * chord_score) / weight
        else:
            base = onset_score
    else:
        base = onset_score

    intervals = np.diff(beat_times)
    median = float(np.median(intervals))
    if median > 0:
        irregular = float(np.mean(np.abs(intervals - median) > MAX_REGULAR_DEVIATION * median))
    else:
        irregular = 1.0
    return float(base - params.regularity_weight * irregular)


def align_downbeats(
    raw: RawBeats, chord_changes: Sequence[float], params: BeatChoiceParams
) -> RawBeats:
    """Move the downbeat flags to the 4/4 phase that best matches the chord changes.

    Each phase 0..3 is scored by the share of ``chord_changes`` within
    ``chord_tolerance_sec`` of one of its downbeats. The tracker phase is the beat index of the
    first tracker downbeat (0 when there is none). The tracker downbeats are kept when fewer
    than two chord changes are given, when the best phase is the tracker phase, when two phases
    tie, or when the best phase wins by at most ``margin``. Beat times are never changed: only
    the downbeat times are replaced by the beats of the winning phase.
    """
    times = np.asarray(raw.beats, dtype=np.float64)
    chords = _finite_sorted(chord_changes)
    if chords.size < 2 or times.size < 2 or not np.all(np.isfinite(times)):
        return raw
    if np.any(np.diff(times) <= 0):
        return raw
    current = _downbeat_phase(times, raw.downbeats)
    scores = [
        _phase_score(times, chords, phase, params.chord_tolerance_sec)
        for phase in range(DEFAULT_BEATS_PER_BAR)
    ]
    winners = [phase for phase, score in enumerate(scores) if score == max(scores)]
    if len(winners) != 1:
        return raw
    winner = winners[0]
    if winner == current or scores[winner] <= scores[current] + params.margin:
        return raw
    return RawBeats(beats=raw.beats, downbeats=_floats(times[winner::DEFAULT_BEATS_PER_BAR]))


def choose_beats(
    raw: RawBeats,
    duration: float,
    onsets: Sequence[float],
    chord_changes: Sequence[float] = (),
    params: BeatChoiceParams | None = None,
) -> BeatChoice:
    """Pick the beat grid that scores best against the note onsets and the chord changes.

    The candidates are the tracker grid, the tracker rescaled by ``params.tempo_candidates``,
    the constant-tempo grid of ``constant_tempo_beats`` and the onset autocorrelation grid of
    ``onset_tempo_beats`` together with its half and double tempo. The onset source only joins
    when its tempo differs from the tracker's by more than ``_ONSET_PHASE_TEMPO_TOLERANCE``
    octaves: when the tracker already has that tempo it also owns the reliable phase, and the
    coverage phase of the onset grid can sit on a subdivision. The tracker grid wins unless
    another candidate scores higher than it by more than ``params.margin``, in which case the
    highest score wins. Candidates whose median interval implies a tempo outside
    ``CANDIDATE_MIN_BPM`` to ``CANDIDATE_MAX_BPM`` are skipped, so a doubled grid at a tempo
    no drummer could keep is never chosen. Plausibility (``is_grid_plausible``) is only a
    diagnostic and never decides. Without two usable tracker beats the constant grid is
    returned directly. The chosen grid's downbeats are then aligned to the chord changes with
    ``align_downbeats``.

    Args:
        raw: The tracker's beat and downbeat times.
        duration: Length of the audio in seconds.
        onsets: Note onset times in seconds.
        chord_changes: Times where the set of sounding pitch classes changes.
        params: Tuning knobs; defaults to ``BeatChoiceParams()``.

    Returns:
        The chosen grid, its score, the tempo factor, whether it is constant-tempo and the
        candidate source.

    Raises:
        ValueError: If ``duration`` is not positive.
    """
    knobs = BeatChoiceParams() if params is None else params
    if not _has_usable_beats(raw):
        constant = align_downbeats(constant_tempo_beats(onsets, duration), chord_changes, knobs)
        return BeatChoice(
            raw=constant,
            factor=1.0,
            score=score_beats(constant, onsets, chord_changes, knobs),
            used_constant=True,
            source="constant",
        )

    tracker = align_downbeats(raw, chord_changes, knobs)
    best = BeatChoice(
        raw=tracker,
        factor=1.0,
        score=score_beats(tracker, onsets, chord_changes, knobs),
        used_constant=False,
        source="tracker",
    )
    threshold = best.score + knobs.margin
    candidates: list[tuple[float, RawBeats, bool, BeatChoiceSource]] = [
        (factor, scaled_tempo(raw, factor), False, "scaled")
        for factor in knobs.tempo_candidates
        if factor != 1.0
    ]
    constant = align_downbeats(constant_tempo_beats(onsets, duration), chord_changes, knobs)
    candidates.append((1.0, constant, True, "constant"))
    from_onsets = onset_tempo_beats(onsets, duration, knobs)
    if from_onsets is not None and not _tempo_ratio_is_close(
        from_onsets, raw, _ONSET_PHASE_TEMPO_TOLERANCE
    ):
        variants = [
            _phase_variant(from_onsets, duration, fraction) for fraction in _ONSET_PHASE_VARIANTS
        ]
        variants.append(_phase_from_tracker(from_onsets, raw, duration))
        for grid in variants:
            candidates.append((1.0, grid, False, "onset"))
            candidates.extend(
                (factor, scaled_tempo(grid, factor), False, "onset")
                for factor in knobs.tempo_candidates
                if factor != 1.0
            )
    for factor, candidate, is_constant, source in candidates:
        if not _within_candidate_tempo_range(candidate):
            continue
        aligned = align_downbeats(candidate, chord_changes, knobs)
        score = score_beats(aligned, onsets, chord_changes, knobs)
        if score > threshold and score > best.score:
            best = BeatChoice(
                raw=aligned,
                factor=factor,
                score=score,
                used_constant=is_constant,
                source=source,
            )
    return best


def _onset_strength(times: np.ndarray, duration: float) -> np.ndarray:
    """Return a 5 ms onset-strength signal made of one Gaussian bump per onset time."""
    count = int(np.ceil(duration / ONSET_FRAME_SEC)) + 2
    signal = np.zeros(count, dtype=np.float64)
    half = int(np.ceil(3.0 * ONSET_BUMP_SIGMA_SEC / ONSET_FRAME_SEC))
    offsets = np.arange(-half, half + 1) * ONSET_FRAME_SEC
    bump = np.exp(-0.5 * (offsets / ONSET_BUMP_SIGMA_SEC) ** 2)
    for time in times:
        center = round(float(time) / ONSET_FRAME_SEC)
        start = center - half
        low = max(0, start)
        high = min(count, center + half + 1)
        if low < high:
            signal[low:high] += bump[low - start : high - start]
    return signal


def _onset_autocorrelation(signal: np.ndarray) -> np.ndarray | None:
    """Return the normalised autocorrelation of an onset-strength signal."""
    if signal.size < 8 or not np.any(signal):
        return None
    size = 1 << (2 * signal.size - 1).bit_length()
    spectrum = np.fft.rfft(signal, size)
    autocorrelation = np.fft.irfft(spectrum * np.conj(spectrum), size)[: signal.size]
    if not autocorrelation[0] > 0:
        return None
    return autocorrelation / autocorrelation[0]


def _autocorrelation_period(autocorrelation: np.ndarray) -> float | None:
    """Return the refined lag in seconds of the strongest 40..240 bpm peak."""
    min_lag = max(1, int(np.floor(60.0 / ONSET_MAX_BPM / ONSET_FRAME_SEC)))
    max_lag = min(autocorrelation.size - 2, int(np.ceil(60.0 / ONSET_MIN_BPM / ONSET_FRAME_SEC)))
    if max_lag <= min_lag:
        return None
    peak = min_lag + int(np.argmax(autocorrelation[min_lag : max_lag + 1]))
    left = float(autocorrelation[peak - 1])
    center = float(autocorrelation[peak])
    right = float(autocorrelation[peak + 1])
    denominator = left - 2.0 * center + right
    offset = 0.0 if denominator == 0.0 else 0.5 * (left - right) / denominator
    offset = float(np.clip(offset, -0.5, 0.5))
    return (peak + offset) * ONSET_FRAME_SEC


def _autocorrelation_strength(autocorrelation: np.ndarray, period: float) -> float:
    """Return the autocorrelation value at ``period`` seconds."""
    index = round(period / ONSET_FRAME_SEC)
    return float(autocorrelation[int(np.clip(index, 0, autocorrelation.size - 1))])


def _best_phase_grid(
    times: np.ndarray, period: float, duration: float, tolerance: float
) -> tuple[float, tuple[float, ...]]:
    """Return the onset coverage of the best phase and the grid it produces.

    The phase that covers the most onsets within ``tolerance`` wins. Dense onsets (eighth or
    sixteenth notes) leave many phases with the same coverage, so among the phases tied on
    coverage the one whose grid lines land exactly on onsets wins, which keeps the beat on the
    notated pulse instead of between two subdivisions.
    """
    steps = max(1, round(period / ONSET_FRAME_SEC))
    shares: list[float] = []
    tight: list[float] = []
    for index in range(steps):
        phase = index * period / steps
        distance = np.abs(times - (phase + np.floor((times - phase) / period) * period))
        shares.append(float(np.mean(distance <= tolerance)))
        tight.append(float(np.mean(distance <= ONSET_FRAME_SEC)))
    best_share = max(shares)
    best_index = int(
        np.argmax([tight[i] if shares[i] >= best_share - 1e-9 else -1.0 for i in range(steps)])
    )
    best_phase = best_index * period / steps
    count = int(np.floor((duration - best_phase) / period + 1e-9)) + 1
    beats = tuple(float(best_phase + k * period) for k in range(max(count, 0)))
    return best_share, beats


def _phase_variant(raw: RawBeats, duration: float, fraction: float) -> RawBeats:
    """Return the same tempo shifted by ``fraction`` of its median period."""
    times = _finite_sorted(raw.beats)
    if times.size < 2:
        return raw
    period = float(np.median(np.diff(times)))
    phase = (float(times[0]) + fraction * period) % period
    count = int(np.floor((duration - phase) / period + 1e-9)) + 1
    beats = tuple(phase + k * period for k in range(max(count, 0)))
    return RawBeats(beats=beats, downbeats=beats[::DEFAULT_BEATS_PER_BAR])


def _tempo_ratio_is_close(first: RawBeats, second: RawBeats, tolerance: float) -> bool:
    """Return True when the median intervals of the two grids are within ``tolerance`` octaves."""
    left = _finite_sorted(first.beats)
    right = _finite_sorted(second.beats)
    if left.size < 2 or right.size < 2:
        return False
    left_period = float(np.median(np.diff(left)))
    right_period = float(np.median(np.diff(right)))
    if left_period <= 0 or right_period <= 0:
        return False
    return abs(float(np.log2(left_period / right_period))) <= tolerance


def _phase_from_tracker(raw: RawBeats, tracker: RawBeats, duration: float) -> RawBeats:
    """Return the grid at the tempo of ``raw`` with its phase taken from the first tracker beat."""
    times = _finite_sorted(raw.beats)
    tracker_beats = _finite_sorted(tracker.beats)
    if times.size < 2 or tracker_beats.size == 0:
        return raw
    period = float(np.median(np.diff(times)))
    phase = float(tracker_beats[0]) % period
    count = int(np.floor((duration - phase) / period + 1e-9)) + 1
    beats = tuple(phase + k * period for k in range(max(count, 0)))
    return RawBeats(beats=beats, downbeats=beats[::DEFAULT_BEATS_PER_BAR])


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


def _floats(values: Iterable[float]) -> tuple[float, ...]:
    """Convert an iterable or array of times to a tuple of Python floats."""
    return tuple(float(value) for value in values)


def _has_usable_beats(raw: RawBeats) -> bool:
    """Return True when the grid has at least two finite beats in strictly increasing order."""
    times = np.asarray(raw.beats, dtype=np.float64)
    times = times[np.isfinite(times)]
    return times.size >= 2 and bool(np.all(np.diff(times) > 0))


def _within_candidate_tempo_range(raw: RawBeats) -> bool:
    """Return True when the median interval implies a tempo in the candidate range."""
    times = _finite_sorted(raw.beats)
    if times.size < 2:
        return False
    intervals = np.diff(times)
    intervals = intervals[intervals > 0]
    if intervals.size == 0:
        return False
    bpm = 60.0 / float(np.median(intervals))
    return CANDIDATE_MIN_BPM <= bpm <= CANDIDATE_MAX_BPM


def _finite_sorted(values: Iterable[float]) -> np.ndarray:
    """Return the finite values as a sorted float64 array, keeping duplicates."""
    array = np.asarray(tuple(values), dtype=np.float64)
    return np.sort(array[np.isfinite(array)])


def _anchor_time(downbeats: Iterable[float], beats: np.ndarray) -> float:
    """Return the first finite downbeat, or the first beat when there is no downbeat."""
    finite = _finite_sorted(downbeats)
    return float(finite[0]) if finite.size else float(beats[0])


def _downbeats_from_anchor(beats: np.ndarray, anchor: float) -> tuple[float, ...]:
    """Return the beat nearest ``anchor`` and every fourth beat after it."""
    index = int(np.argmin(np.abs(beats - anchor))) % DEFAULT_BEATS_PER_BAR
    return _floats(beats[index::DEFAULT_BEATS_PER_BAR])


def _has_neighbour(query: np.ndarray, reference: np.ndarray, tolerance: float) -> np.ndarray:
    """Return a mask of the ``query`` times with a ``reference`` time within ``tolerance``."""
    if reference.size == 0:
        return np.zeros(query.shape, dtype=bool)
    position = np.searchsorted(reference, query)
    right = np.clip(position, 0, reference.size - 1)
    left = np.clip(position - 1, 0, reference.size - 1)
    distance = np.minimum(np.abs(reference[right] - query), np.abs(query - reference[left]))
    return distance <= tolerance


def _downbeat_phase(times: np.ndarray, downbeats: Iterable[float]) -> int:
    """Return the beat index of the first tracker downbeat modulo four, defaulting to 0."""
    finite = _finite_sorted(downbeats)
    if finite.size == 0:
        return 0
    return int(np.argmin(np.abs(times - finite[0]))) % DEFAULT_BEATS_PER_BAR


def _phase_score(times: np.ndarray, chords: np.ndarray, phase: int, tolerance: float) -> float:
    """Return the share of ``chords`` within ``tolerance`` of the downbeats of ``phase``."""
    downbeats = times[phase::DEFAULT_BEATS_PER_BAR]
    if downbeats.size == 0:
        return 0.0
    return float(np.mean(_has_neighbour(chords, downbeats, tolerance)))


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
