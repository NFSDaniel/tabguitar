# ADR-0002: Packaging with PyInstaller (onedir)

- Status: accepted (spike A, step 4)
- Date: 2026-12-11

## Context

The plan needs Demucs (`htdemucs_6s`), Basic Pitch (ONNX) and beat_this to run inside a frozen
Windows app, on a clean machine, with no network. The spike (`spikes/packaging/`) freezes a worker that
separates a 10 s mix, transcribes the guitar stem and tracks beats, then runs it in Windows Sandbox
(`<Networking>Disable</Networking>`, no network adapter up, `dist` mounted read-only).

## Decision

**PyInstaller `--onedir` works. Plan B (portable Python) is not needed.** Build:

```
python -m uv run --project backend --with pyinstaller pyinstaller spikes/packaging/spike.spec \
    --noconfirm --distpath spikes/packaging/dist --workpath spikes/packaging/build
python -m uv run --project backend python spikes/packaging/prepare_dist.py
```

PyInstaller is run with `uv run --with`, so it is **not** added to `pyproject.toml`/`uv.lock` yet
(decide at step 38 whether to pin it in a `packaging` dependency group).

### What the spec needed

- `collect_data_files` + `collect_dynamic_libs` for: librosa, lazy_loader, resampy, demucs, beat_this,
  basic_pitch, pretty_midi, soundfile (libsndfile DLL), soxr, onnxruntime, numba, torchaudio.
- `collect_submodules` for tabstudio, librosa, demucs, beat_this, basic_pitch (lazy imports); hidden import
  of `pkg_resources` (resampy, needs `setuptools<81`).
- **`vcruntime140_threads.dll` copied by hand from `System32`.** `torch_cpu.dll` imports it; PyInstaller
  does not bundle it and a clean Windows has no VC++ redistributable. The first Sandbox run failed with
  `WinError 126` on `torch\lib\shm.dll` until this was added. The installer must ship it (or the VC++
  redistributable). Verified by scanning every bundled DLL/pyd with `pefile`: this was the only missing
  system runtime DLL (`tbb12.dll`, an optional numba threading layer, is also absent and harmless).
- Excludes: tensorboard, tensorflow, tkinter, matplotlib, IPython, pytest, sphinx, `torch.distributed._tensor`.
  **Do not exclude `torch.testing`**: `torch.autograd.gradcheck` imports it at startup. `.lib` files and
  `torch/include` are filtered out of the bundle.
- `multiprocessing.freeze_support()` first in `__main__`, then `paths.configure_runtime_env()` before
  numba/torch import (sets `NUMBA_CACHE_DIR`, `TORCH_HOME` under `%LOCALAPPDATA%\TabStudio\cache`).
- Models are copied next to the exe (`<exe folder>\models`), matching `paths.models_dir()` in frozen mode.
- torchaudio 2.11.1 with torch 2.15.0 imports and works frozen (beat_this uses it for the mel spectrogram).
- Basic Pitch calls `librosa.load`; librosa, lazy_loader and soundfile freeze fine with the collections above.

## Measurements (Windows Sandbox, no network, 8 GB RAM; dev machine Ryzen 5 3600 for the local run)

| Metric | Value |
|---|---|
| `dist/spike_worker` total | 1.3 GB (`_internal` ~1.2 GB + 130 MB models). torch ~380 MB; `torch_cpu.dll` (295 MB) appears **twice** (`_internal/` and `_internal/torch/lib/`, byte-identical): a ~295 MB saving to investigate at step 38 |
| Cold start (imports torch etc., first run) | `import_core` 9.6 s; process total 40.6 s on run 1 |
| Demucs load / separate 10 s | 0.9 s / 7.2 s (run 2: 1.2 s / 7.8 s) |
| Basic Pitch on 10 s | 22.2 s on first run, 9.5 s on second (ONNX / numba warm-up caches) |
| beat_this on 10 s | 0.65 s |
| Peak working set | 1262 MB (run 1), 1163 MB (run 2) |
| Wall clock whole exe | 44.3 s (run 1), 32.2 s (run 2); exit code 0 both |
| Local frozen vs. dev (non-frozen) | identical counts (65 notes, 31 beats, 17 downbeats); Sandbox gave 66 notes, 31 / 17 beats (ORT thread-order float noise) |

Sandbox output: `network_reachable: false`, `frozen: true`, all three models loaded from `<exe>\models`.

## Caveats

- The synthetic fixture is not real guitar: Demucs routes almost all of its energy to `bass`
  (stem RMS 0.476) and the `guitar` stem is nearly silent (RMS 0.00013, non-zero, 10 s of valid PCM).
  The 66 notes are therefore from a near-silent stem; they prove the pipeline runs, **not** transcription
  quality. Real-guitar quality is measured in step 22.
- The Sandbox has no GPU and a default CPU allocation; times are indicative. Basic Pitch time (librosa load +
  ONNX on CPU) is the largest stage for a 10 s clip and must be profiled in step 11 (`predict()` per window).
- Build time is ~4 minutes; the 1.3 GB `dist` is the main installer-size risk (step 38/39).

## Consequences

- Plan §2 "Împachetare" stands: PyInstaller `--onedir`, two exes sharing libraries.
- Step 38 must bundle `vcruntime140_threads.dll` and consider removing the duplicated `torch_cpu.dll`.
- The worker must be able to run with only `<exe folder>\models` and a writable `%LOCALAPPDATA%`.
