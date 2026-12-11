"""Cut a 10 s mono-mix WAV (guitar + drums) from the sync fixture for the packaging spike."""

import sys
from pathlib import Path

import soundfile as sf

SECONDS = 10
START_SEC = 20


def main(fixture_dir: str, dst: str) -> None:
    """Write the 10 s excerpt of guitar + drums to ``dst``."""
    sr = None
    mix = None
    for name in ("guitar.flac", "drums.flac"):
        data, sr = sf.read(Path(fixture_dir) / name, dtype="float32", always_2d=True)
        part = data[START_SEC * sr : (START_SEC + SECONDS) * sr]
        mix = part if mix is None else mix + part
    sf.write(dst, mix * 0.7, sr, subtype="PCM_24")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
