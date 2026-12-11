"""Deterministic synthetic guitar and drum stems with ground-truth timing."""

import math
from typing import Any

import numpy as np

DECAY = 0.996
CLICK_DURATION_SEC = 0.03


def _pluck_excitation(rng: np.random.Generator, length: int) -> np.ndarray:
    """Return a zero-mean, low-frequency-weighted excitation derived from uniform noise.

    Plain white noise leaves random harmonic peaks that can outrank the fundamental
    over a second of decay; integrating the noise twice (with detrending) keeps the
    energy in the low partials so the pitch is stable across seeds.
    """
    shaped = rng.uniform(-1.0, 1.0, size=length)
    for _ in range(2):
        shaped = np.cumsum(shaped)
        shaped -= np.linspace(shaped[0], shaped[-1], length)
    shaped -= shaped.mean()
    return shaped / np.max(np.abs(shaped))


def karplus_strong(midi: int, dur_sec: float, sr: int = 44100, seed: int = 0) -> np.ndarray:
    """Return a plucked-string tone at the given MIDI pitch as float32 mono audio."""
    freq = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    # The two-tap averaging filter contributes a half-sample delay; the rest is fractional.
    loop_delay = sr / freq - 0.5
    n_int = int(loop_delay)
    frac = loop_delay - n_int
    n_out = max(1, round(dur_sec * sr))
    head = n_int + 2

    rng = np.random.default_rng(seed)
    buf = np.zeros(head + n_out, dtype=np.float64)
    buf[:head] = _pluck_excitation(rng, head)

    prev = (1.0 - frac) * buf[head - 1 - n_int] + frac * buf[head - 2 - n_int]
    for n in range(head, head + n_out):
        cur = (1.0 - frac) * buf[n - n_int] + frac * buf[n - n_int - 1]
        buf[n] = DECAY * 0.5 * (cur + prev)
        prev = cur

    out = buf[head:]
    peak = float(np.max(np.abs(out)))
    if peak > 0.0:
        out = out * (0.8 / peak)
    return out.astype(np.float32)


def click(sr: int = 44100, accent: bool = False) -> np.ndarray:
    """Return a short decaying sine click; accented clicks are higher and louder."""
    n = round(CLICK_DURATION_SEC * sr)
    t = np.arange(n) / sr
    freq = 2500.0 if accent else 1500.0
    amp = 1.0 if accent else 0.5
    return (amp * np.sin(2.0 * np.pi * freq * t) * np.exp(-t / 0.006)).astype(np.float32)


def distort(x: np.ndarray, drive: float) -> np.ndarray:
    """Apply tanh waveshaping; a drive of zero or less returns a copy of the input."""
    if drive <= 0.0:
        return np.array(x, dtype=np.float32, copy=True)
    shaped = np.tanh(drive * x) / np.tanh(drive)
    return np.clip(shaped, -1.0, 1.0).astype(np.float32)


def _beat_grid(total_beats: int, start_bpm: float, end_bpm: float) -> tuple[np.ndarray, np.ndarray]:
    """Return beat times and per-beat intervals for a linear tempo ramp."""
    if total_beats == 1:
        bpm = np.array([start_bpm], dtype=np.float64)
    else:
        idx = np.arange(total_beats, dtype=np.float64)
        bpm = start_bpm + (end_bpm - start_bpm) * idx / (total_beats - 1)
    intervals = 60.0 / bpm
    beats = np.concatenate(([0.0], np.cumsum(intervals[:-1])))
    return beats, intervals


def _beat_to_time(q: float, beats: np.ndarray, intervals: np.ndarray) -> float:
    """Map a fractional beat index to seconds, extrapolating past the last beat."""
    last = len(beats) - 1
    if q <= last:
        return float(np.interp(q, np.arange(len(beats), dtype=np.float64), beats))
    return float(beats[-1] + (q - last) * intervals[-1])


def _mix(buf: np.ndarray, src: np.ndarray, start: int) -> None:
    """Add src into buf starting at sample index start, clipping at the buffer end."""
    if start < 0 or start >= len(buf):
        return
    end = min(start + len(src), len(buf))
    buf[start:end] += src[: end - start]


def render(spec: dict[str, Any], sr: int = 44100) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Render guitar and drum stems from a song spec and return them with ground truth."""
    beats_per_bar = int(spec["beats_per_bar"])
    pickup = int(spec["pickup_beats"])
    n_bars = int(spec["n_bars"])
    total_beats = pickup + n_bars * beats_per_bar
    if total_beats < 1:
        raise ValueError("spec must contain at least one beat")

    beats, intervals = _beat_grid(total_beats, float(spec["start_bpm"]), float(spec["end_bpm"]))
    duration = float(beats[-1] + intervals[-1])
    n_total = math.ceil(duration * sr)

    guitar = np.zeros(n_total, dtype=np.float64)
    note_truth: list[dict[str, Any]] = []
    for index, (bar, pos16, dur16, midi) in enumerate(spec.get("notes", [])):
        q_on = pickup + bar * beats_per_bar + pos16 / 4.0
        q_off = q_on + dur16 / 4.0
        t_on = _beat_to_time(q_on, beats, intervals)
        t_off = _beat_to_time(q_off, beats, intervals)
        tone = karplus_strong(int(midi), t_off - t_on, sr, seed=index)
        _mix(guitar, tone, round(t_on * sr))
        note_truth.append(
            {
                "t_onset": t_on,
                "t_offset": t_off,
                "midi": int(midi),
                "bar": int(bar),
                "pos16": int(pos16),
                "dur16": int(dur16),
            }
        )

    guitar_out = distort(guitar, float(spec.get("distortion", 0.0)))
    peak = float(np.max(np.abs(guitar_out))) if n_total > 0 else 0.0
    if peak > 0.0:
        guitar_out = guitar_out * np.float32(0.9 / peak)

    drums = np.zeros(n_total, dtype=np.float64)
    accent_click = click(sr, accent=True)
    plain_click = click(sr, accent=False)
    for i, t in enumerate(beats):
        is_downbeat = i >= pickup and (i - pickup) % beats_per_bar == 0
        hit = accent_click if is_downbeat else plain_click
        _mix(drums, hit, round(float(t) * sr))

    downbeats = [float(beats[i]) for i in range(pickup, total_beats, beats_per_bar)]
    stems = {
        "guitar": guitar_out.astype(np.float32),
        "drums": drums.astype(np.float32),
    }
    truth: dict[str, Any] = {
        "duration_sec": duration,
        "beats": [float(b) for b in beats],
        "downbeats": downbeats,
        "notes": note_truth,
    }
    return stems, truth
