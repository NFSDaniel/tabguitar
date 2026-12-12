"""Metronome click track rendering for TabStudio.

``render_click`` turns a beat map into a mono float32 click track. Downbeats get a
higher, louder click than the other beats. Beats outside ``[0, duration_sec]`` are
ignored, and a click that runs past the end of the track is truncated.
"""

from __future__ import annotations

import numpy as np

from tabstudio.song_model import BeatMap

CLICK_DURATION_SEC = 0.030
CLICK_DECAY_SEC = 0.005
DOWNBEAT_FREQ_HZ = 1760.0
DOWNBEAT_AMPLITUDE = 0.9
BEAT_FREQ_HZ = 880.0
BEAT_AMPLITUDE = 0.5


def render_click(beat_map: BeatMap, duration_sec: float, sr: int = 44100) -> np.ndarray:
    """Render a mono click track with one click per beat inside the duration.

    Each click is a decaying cosine that starts at full amplitude on the beat
    sample, so its peak falls on the beat time (rounded to the nearest sample).
    Downbeats use a higher frequency and a larger amplitude than other beats.
    Beats with ``t < 0`` or ``t > duration_sec`` are skipped. Clicks that extend
    past the end of the track are truncated, never wrapped. The output is clipped
    to [-1, 1].

    Args:
        beat_map: Beats to render; only ``t`` and ``downbeat`` are used.
        duration_sec: Length of the output track in seconds; must be non-negative.
        sr: Sample rate in Hz; must be positive.

    Returns:
        A float32 array of shape ``(round(duration_sec * sr),)``.

    Raises:
        ValueError: If ``duration_sec`` is negative or ``sr`` is not positive.
    """
    if duration_sec < 0:
        raise ValueError(f"duration_sec must be non-negative, got {duration_sec}")
    if sr <= 0:
        raise ValueError(f"sr must be positive, got {sr}")

    total = round(duration_sec * sr)
    track = np.zeros(total, dtype=np.float64)
    click_len = max(1, round(CLICK_DURATION_SEC * sr))
    local_t = np.arange(click_len) / sr
    envelope = np.exp(-local_t / CLICK_DECAY_SEC)

    for beat in beat_map.beats:
        if beat.t < 0 or beat.t > duration_sec:
            continue
        if beat.downbeat:
            freq, amplitude = DOWNBEAT_FREQ_HZ, DOWNBEAT_AMPLITUDE
        else:
            freq, amplitude = BEAT_FREQ_HZ, BEAT_AMPLITUDE
        start = round(beat.t * sr)
        end = min(start + click_len, total)
        if start >= end:
            continue
        click = amplitude * np.cos(2.0 * np.pi * freq * local_t) * envelope
        track[start:end] += click[: end - start]

    return np.clip(track, -1.0, 1.0).astype(np.float32)
