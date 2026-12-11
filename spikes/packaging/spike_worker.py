"""Spike A worker: run Demucs, Basic Pitch and beat_this on a short WAV inside a frozen app.

Usage: spike_worker <input.wav> <output_dir>
Writes <output_dir>/guitar.wav and <output_dir>/spike_result.json, and prints the JSON.
"""

import multiprocessing
import sys
import time

_T0 = time.perf_counter()


def _peak_working_set_mb() -> float:
    """Return the peak working set of this process in MiB (Windows only)."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(Counters),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return round(counters.PeakWorkingSetSize / 2**20, 1)


def _network_reachable() -> bool:
    """Return True if a TCP connection to a public address succeeds."""
    import socket

    try:
        socket.create_connection(("1.1.1.1", 443), timeout=2).close()
    except OSError:
        return False
    return True


def run(input_wav: str, out_dir: str) -> dict:
    """Run the three models and return the measurements."""
    from pathlib import Path

    from tabstudio import paths

    paths.configure_runtime_env()  # must precede the numba / torch imports

    result: dict = {"frozen": paths.is_frozen(), "timings_sec": {}}
    timings = result["timings_sec"]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    t = time.perf_counter()
    import numpy as np
    import soundfile as sf
    import torch
    from tabstudio import models

    timings["import_core"] = round(time.perf_counter() - t, 2)
    result["versions"] = {"torch": torch.__version__, "numpy": np.__version__}

    # Demucs -> guitar.wav
    t = time.perf_counter()
    from demucs.apply import apply_model

    model = models.load_demucs()
    timings["demucs_load"] = round(time.perf_counter() - t, 2)
    audio, sr = sf.read(input_wav, dtype="float32", always_2d=True)
    assert sr == model.samplerate, f"expected {model.samplerate} Hz, got {sr}"
    wav = torch.from_numpy(audio.T.copy())
    if wav.shape[0] == 1:
        wav = wav.repeat(2, 1)
    t = time.perf_counter()
    with torch.inference_mode():
        sources = apply_model(
            model, wav[None], device="cpu", split=True, overlap=0.25, progress=False
        )[0]
    timings["demucs_separate"] = round(time.perf_counter() - t, 2)
    guitar = sources[model.sources.index("guitar")].numpy().T
    guitar_path = out / "guitar.wav"
    sf.write(str(guitar_path), guitar, sr, subtype="PCM_24")
    result["demucs"] = {
        "sources": list(model.sources),
        "guitar_rms": round(float(np.sqrt(np.mean(guitar**2))), 5),
        "guitar_peak": round(float(np.abs(guitar).max()), 4),
        "stem_rms": {
            name: round(float(sources[i].pow(2).mean().sqrt()), 5)
            for i, name in enumerate(model.sources)
        },
    }

    # Basic Pitch (ONNX) -> note count
    t = time.perf_counter()
    from basic_pitch.inference import predict

    _, _, note_events = predict(
        str(guitar_path),
        models.basic_pitch_model_path(),
        onset_threshold=0.3,
        frame_threshold=0.2,
    )
    timings["basic_pitch"] = round(time.perf_counter() - t, 2)
    result["basic_pitch"] = {"notes": len(note_events)}

    # beat_this -> beat and downbeat counts
    t = time.perf_counter()
    from beat_this.inference import Audio2Beats

    tracker = Audio2Beats(str(models.models_dir() / "beat_this" / "final0.ckpt"), "cpu", dbn=False)
    with torch.inference_mode():
        beats, downbeats = tracker(audio.mean(axis=1), sr)
    timings["beat_this"] = round(time.perf_counter() - t, 2)
    result["beat_this"] = {"beats": len(beats), "downbeats": len(downbeats)}

    result["timings_sec"]["total_from_start"] = round(time.perf_counter() - _T0, 2)
    result["peak_working_set_mb"] = _peak_working_set_mb()
    result["network_reachable"] = _network_reachable()
    return result


def main() -> int:
    """Entry point."""
    import json

    if len(sys.argv) != 3:
        print("usage: spike_worker <input.wav> <output_dir>", file=sys.stderr)
        return 2
    result = run(sys.argv[1], sys.argv[2])
    text = json.dumps(result, indent=2)
    with open(f"{sys.argv[2]}/spike_result.json", "w", encoding="utf-8") as handle:
        handle.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
