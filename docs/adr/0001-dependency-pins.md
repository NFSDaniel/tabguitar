# ADR-0001: Dependency pins and environment

- Status: accepted
- Date: 2026-12-11

## Context

TabStudio runs fully offline on CPU and must be reproducible and packageable. The AI
dependencies (Demucs, Basic Pitch, beat_this) pull in conflicting or heavy transitive
packages (TensorFlow, CUDA wheels), so the combination had to be resolved and verified
on the development machine (Windows 11, Python 3.11.9, no CUDA).

## Decision

Environment managed by **uv** (0.13.x); `backend/uv.lock` is committed. `requires-python = "==3.11.*"`.

| Package | Pinned / resolved | Why |
|---|---|---|
| torch | 2.15.0+cpu | From the `pytorch-cpu` index (`explicit = true`); no CUDA. |
| torchaudio | 2.11.1+cpu | Same index. Version number differs from torch's (torchaudio is in maintenance); imports fine and demucs does not use its I/O. |
| demucs | ==4.0.1 | Fixed by the plan; `htdemucs_6s` is available. |
| basic-pitch | 0.4.0 | ONNX backend only (see below). |
| beat_this | 1.1.0, git rev `b95c8ab0c58c2d9fcfd40508ae8dffbc05ac4f5c` | Not on PyPI; pinned to a commit. |
| numpy | 2.4.6 | Accepted by all packages above. |
| onnxruntime | 1.32.0 | Runs Basic Pitch (`nmp.onnx`, shipped inside basic-pitch). |
| soundfile | 0.14.0 (libsndfile 1.2.2) | Reads/writes MP3, WAV, FLAC, OGG. |
| soxr | 1.2.0 | High-quality resampling. |
| setuptools | <81 (80.10.2) | `resampy` (a basic-pitch dependency) still imports `pkg_resources`. |
| starlette | ==1.10.0 | Local HTTP API and static frontend (step 23). |
| uvicorn | ==0.56.0 | ASGI server for Starlette (step 23). |
| pywebview | ==6.2.1 | Native window (WebView2 on Windows, WebKit on macOS) (step 25); pulls pythonnet/clr-loader/bottle on Windows and pyobjc on macOS. |
| httpx | ==0.29.0 (dev) | Test client for the Starlette app (step 23). |
| pytest 9.2.0, ruff 0.17.7 | dev group | |

### No TensorFlow

basic-pitch 0.4.0 declares `tensorflow` as a hard dependency on every platform except macOS.
We override it away with `override-dependencies = ["tensorflow; sys_platform == 'never'"]`.
Consequences:

- `uv pip check` reports exactly one "incompatibility": basic-pitch wants `tensorflow`, which is
  intentionally absent. This is expected and verified harmless: Basic Pitch runs on
  `nmp.onnx` through onnxruntime and `tensorflow` is never imported.
- `uv.lock` still contains a tensorflow entry, guarded by the impossible marker; it is never installed.
- Basic Pitch logs warnings about missing CoreML/TFLite/TensorFlow at import. They are harmless.

### MP3 without FFmpeg

`scripts/check_env.py` check (c) writes and reads back a 1 s MP3 with soundfile: it passes, so
**FFmpeg is not needed** (libsndfile 1.2.2 bundles the MP3 codec).

### Tooling

Ruff is configured once in a root `ruff.toml` (line length 100, LF line endings) so it covers
both `backend/` and `scripts/`. `.gitattributes` forces LF.

## Consequences

- `uv sync --project backend --locked` reproduces the environment from scratch.
- The same lockfile installs on macOS arm64 (`uv` fetches CPython 3.11 and the CPU wheels from the
  `pytorch-cpu` index; verified 2026-12-14 with Python 3.11.18, torch 2.15.0, numpy 2.4.6). The
  Windows-only packaging steps (`PyInstaller`, Inno Setup) do not run on macOS.
- `scripts/check_env.py` also imports the submodules the pipeline needs
  (`demucs.pretrained`, `demucs.apply`, `basic_pitch.inference`, `beat_this.inference`);
  a top-level import alone missed the `pkg_resources` problem.
- Bumping any pin requires re-running `check_env.py` and updating this ADR.
