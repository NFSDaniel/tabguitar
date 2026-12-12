"""How much guitar the separated guitar stem holds, compared with the full mix.

Demucs always writes a guitar stem, even for a song without a guitar; Basic Pitch
then turns the leftovers of other instruments into many low-confidence notes. The
ratio RMS(guitar stem) / RMS(mix) tells the app when the TAB is likely a rough
guess, so it can say so. The result is written to ``analysis/guitar_presence.json``
next to ``song.json`` and does not change the song format.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from tabstudio.stages import StageStore

GUITAR_STEM = Path("stems") / "guitar.flac"
MIX = Path("audio") / "mix.flac"
OUTPUT = Path("analysis") / "guitar_presence.json"

# Provisional: a pop song with no guitar measured 0.071. To be calibrated with real
# guitar songs (Step 22c).
WEAK_RATIO = 0.12

_BLOCK_FRAMES = 1 << 16


@dataclass(frozen=True)
class GuitarPresence:
    """RMS levels of the guitar stem and the mix, their ratio and the weak flag."""

    guitar_rms: float
    mix_rms: float
    ratio: float
    weak: bool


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


def measure(guitar_rms: float, mix_rms: float, threshold: float = WEAK_RATIO) -> GuitarPresence:
    """Build a ``GuitarPresence`` from two RMS levels; a silent mix counts as weak guitar."""
    ratio = guitar_rms / mix_rms if mix_rms > 0.0 else 0.0
    return GuitarPresence(
        guitar_rms=guitar_rms, mix_rms=mix_rms, ratio=ratio, weak=ratio < threshold
    )


def write_guitar_presence(song_dir: Path) -> GuitarPresence:
    """Measure ``stems/guitar.flac`` against ``audio/mix.flac`` and write ``analysis/guitar_presence.json``.

    Raises:
        FileNotFoundError: If the guitar stem or the mix is missing.
    """
    presence = measure(file_rms(song_dir / GUITAR_STEM), file_rms(song_dir / MIX))
    StageStore(song_dir).atomic_write_json(OUTPUT, asdict(presence))
    return presence
