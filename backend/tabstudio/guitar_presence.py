"""How much guitar the separated guitar stem holds, compared with the full mix.

Demucs always writes a guitar stem, even for a song without a guitar; Basic Pitch
then turns the leftovers of other instruments into many low-confidence notes. The
ratio RMS(guitar stem) / RMS(mix) tells the app when the TAB is likely a rough
guess, so it can say so. The result is written to ``analysis/guitar_presence.json``
next to ``song.json`` and does not change the song format.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import soundfile as sf

from tabstudio.stages import StageStore

GUITAR_STEM = Path("stems") / "guitar.flac"
OTHER_STEM = Path("analysis") / "other.flac"
MIX = Path("audio") / "mix.flac"
OUTPUT = Path("analysis") / "guitar_presence.json"

# Calibrated on the real material available on the development machine: Demucs keeps
# 0.95-1.00 of the mix energy in the guitar stem for the GuitarSet acoustic-guitar recordings
# (step 45), while a pop song with no guitar measured 0.071 (2026-12-12). No real band mix with
# a clear guitar has been measured, so the threshold stays at the old provisional 0.12, which
# sits in that gap, instead of being moved to the midpoint. Change it only with a real band mix.
WEAK_RATIO = 0.12

_BLOCK_FRAMES = 1 << 16

REST_STEM = Path("stems") / "rest.flac"
VOCALS_STEM = Path("stems") / "vocals.flac"

ConcreteGuitarSource = Literal["guitar", "guitar+other", "melodic", "mix"]


@dataclass(frozen=True)
class GuitarPresence:
    """RMS levels of the guitar stem and the mix, their ratio, weak flag and source used."""

    guitar_rms: float
    mix_rms: float
    ratio: float
    weak: bool
    source_used: str = "guitar"


def file_rms(path: Path) -> float:
    """Return the RMS over all samples and channels of the audio file at ``path``.

    The file is read in blocks, so long songs do not need to fit in memory.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
    """
    if not path.is_file():
        raise FileNotFoundError(path)
    total = 0.0
    count = 0
    for block in sf.blocks(str(path), blocksize=_BLOCK_FRAMES, dtype="float32", always_2d=True):
        samples = block.astype(np.float64, copy=False)
        total += float(np.sum(samples * samples))
        count += samples.size
    return math.sqrt(total / count) if count > 0 else 0.0


def sum_rms(paths: Sequence[Path]) -> float:
    """Return the RMS of the sample-wise sum of the audio files in ``paths``.

    Reads in blocks so long songs do not need to fit in memory.

    Raises:
        ValueError: If ``paths`` is empty.
        FileNotFoundError: If any path does not exist.
    """
    if not paths:
        raise ValueError("paths must not be empty")
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    total = 0.0
    count = 0
    with contextlib.ExitStack() as stack:
        handles = [stack.enter_context(sf.SoundFile(str(p))) for p in paths]
        while True:
            chunks = [h.read(_BLOCK_FRAMES, dtype="float32", always_2d=True) for h in handles]
            max_frames = max(c.shape[0] for c in chunks)
            if max_frames == 0:
                break
            channels = chunks[0].shape[1]
            acc = np.zeros((max_frames, channels), dtype=np.float64)
            for chunk in chunks:
                if chunk.shape[0] > 0:
                    acc[: chunk.shape[0]] += chunk
            total += float(np.sum(acc * acc))
            count += acc.size
    return math.sqrt(total / count) if count > 0 else 0.0


def measure(
    guitar_rms: float,
    mix_rms: float,
    threshold: float = WEAK_RATIO,
    *,
    source_used: str = "guitar",
) -> GuitarPresence:
    """Build a ``GuitarPresence`` from two RMS levels; a silent mix counts as weak guitar."""
    ratio = guitar_rms / mix_rms if mix_rms > 0.0 else 0.0
    return GuitarPresence(
        guitar_rms=guitar_rms,
        mix_rms=mix_rms,
        ratio=ratio,
        weak=ratio < threshold,
        source_used=source_used,
    )


def resolve_guitar_source(song_dir: Path, threshold: float = WEAK_RATIO) -> ConcreteGuitarSource:
    """Choose the transcription source for ``song_dir`` based on stem-to-mix RMS ratios.

    Uses ``"guitar"`` when ``RMS(guitar) / RMS(mix) >= threshold``, otherwise tries
    ``"guitar+other"`` against the same threshold, then ``"melodic"`` (guitar + rest +
    vocals). When even that is weak relative to the mix, the energy sits elsewhere (for
    example a solo guitar that Demucs put into the bass stem), so the full mix is used
    (``"mix"``). Missing rest or vocals stems keep the ``"melodic"`` fallback.
    """
    mix_rms = file_rms(song_dir / MIX)
    if mix_rms <= 0.0:
        return "melodic"
    guitar_rms = file_rms(song_dir / GUITAR_STEM)
    if guitar_rms / mix_rms >= threshold:
        return "guitar"
    guitar_other_rms = sum_rms((song_dir / GUITAR_STEM, song_dir / OTHER_STEM))
    if guitar_other_rms / mix_rms >= threshold:
        return "guitar+other"
    melodic_paths = (song_dir / GUITAR_STEM, song_dir / REST_STEM, song_dir / VOCALS_STEM)
    if not all(path.is_file() for path in melodic_paths):
        return "melodic"
    if sum_rms(melodic_paths) / mix_rms >= threshold:
        return "melodic"
    return "mix"


def write_guitar_presence(song_dir: Path, *, source_used: str = "guitar") -> GuitarPresence:
    """Measure ``stems/guitar.flac`` against ``audio/mix.flac`` and write ``analysis/guitar_presence.json``.

    Raises:
        FileNotFoundError: If the guitar stem or the mix is missing.
    """
    presence = measure(
        file_rms(song_dir / GUITAR_STEM),
        file_rms(song_dir / MIX),
        source_used=source_used,
    )
    StageStore(song_dir).atomic_write_json(OUTPUT, asdict(presence))
    return presence
