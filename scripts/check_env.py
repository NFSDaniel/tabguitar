"""Verify that the TabStudio Python environment is complete and offline-friendly."""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import platform
import sys
import tempfile
from pathlib import Path

PACKAGES = [
    "torch",
    "torchaudio",
    "numpy",
    "demucs",
    "basic_pitch",
    "beat_this",
    "soundfile",
    "soxr",
    "onnxruntime",
]
# Submodules the pipeline really uses; top-level imports alone can hide missing dependencies.
SUBMODULES = [
    "demucs.pretrained",
    "demucs.apply",
    "basic_pitch.inference",
    "beat_this.inference",
]


def _version(module_name: str) -> str:
    """Return the version string of an imported module."""
    module = importlib.import_module(module_name)
    version = getattr(module, "__version__", None)
    if version is not None:
        return str(version)
    dist_name = module_name.replace("_", "-")
    return importlib.metadata.version(dist_name)


def check_imports() -> list[str]:
    """Import every required package and return the list of failures."""
    failures = []
    for name in [*PACKAGES, *SUBMODULES]:
        try:
            importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001 - report any import failure
            failures.append(f"cannot import {name}: {exc!r}")
    return failures


def check_mp3_roundtrip() -> str | None:
    """Write and read back a 1 second MP3 with soundfile (proves FFmpeg is not needed)."""
    import numpy as np
    import soundfile as sf

    sr = 44100
    t = np.arange(sr) / sr
    data = (0.3 * np.sin(2 * np.pi * 440 * t)).astype("float32")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.mp3"
        try:
            sf.write(path, data, sr, format="MP3")
            back, back_sr = sf.read(path, dtype="float32")
        except Exception as exc:  # noqa: BLE001
            return f"soundfile cannot write/read MP3: {exc!r}"
    if back_sr != sr or abs(len(back) - sr) > 4608:
        return f"MP3 round trip looks wrong: sr={back_sr}, frames={len(back)}"
    return None


def main() -> int:
    """Print versions, run the checks and return a process exit code."""
    problems = check_imports()
    print(f"python        {platform.python_version()}")
    for name in PACKAGES:
        try:
            print(f"{name:<13} {_version(name)}")
        except Exception:  # noqa: BLE001
            print(f"{name:<13} (not importable)")
    if not problems:
        import soundfile

        print(f"libsndfile    {soundfile.__libsndfile_version__}")
        import torch

        if torch.version.cuda is not None:
            problems.append(f"(a) torch has CUDA support ({torch.version.cuda}); need CPU build")
        mp3_problem = check_mp3_roundtrip()
        if mp3_problem:
            problems.append(f"(c) {mp3_problem}")
    if importlib.util.find_spec("tensorflow") is not None:
        problems.append("(b) tensorflow is installed; the ONNX backend must be used instead")

    if problems:
        print("\nENVIRONMENT CHECK FAILED:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nOK: environment is complete (CPU torch, no tensorflow, MP3 via libsndfile).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
