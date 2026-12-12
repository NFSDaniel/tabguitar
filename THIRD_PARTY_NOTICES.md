# Third-party notices

TabStudio includes or redistributes the third-party software and models listed below. Licences
were taken from the model manifest (`models/manifest.json`), from package metadata in the Python
environment and the npm packages, or from licence files shipped with them. Entries marked
**verify before release** have no licence file or metadata confirmed locally.

Build-only tools (Vite, TypeScript, ESLint, Vitest, pytest, ruff) are not redistributed and are not
listed. This list covers the direct dependencies in `backend/pyproject.toml` and `frontend/package.json`
and the notable bundled components. Transitive packages that ship inside the build (for example numba,
librosa, scipy, llvmlite and pythonnet) are not yet itemised and must be reviewed before release.

## Python runtime and AI models

### torch 2.15.0+cpu
- Used for: deep-learning runtime for Demucs and beat_this (CPU build).
- License: several permissive licences combined (package metadata: Apache-2.0, BSD-2-Clause,
  BSD-3-Clause, BSL-1.0, ISC, MIT, Zlib, with the LLVM exception). See the LICENSE files in the wheel.

### torchaudio 2.11.1+cpu
- Used for: audio helpers used by beat_this.
- License: BSD (package classifier "BSD License"; LICENSE file in the wheel).
- Project: https://github.com/pytorch/audio

### demucs 4.0.1
- Used for: source separation into stems (`htdemucs_6s`), called through `get_model` and `apply_model`.
- License: MIT.
- Project: https://github.com/facebookresearch/demucs

### Demucs model `htdemucs_6s` (weights and configuration)
- Files: `models/demucs/5c90dfd2-34c22ccb.th` and `models/demucs/htdemucs_6s.yaml`.
- License: MIT (facebookresearch/demucs), per `models/manifest.json`.
- Source: https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/5c90dfd2-34c22ccb.th and
  https://github.com/facebookresearch/demucs/blob/v4.0.1/demucs/remote/htdemucs_6s.yaml

### basic-pitch 0.4.0
- Used for: note transcription, ONNX backend only (TensorFlow is not used).
- License: Apache-2.0 (LICENSE and NOTICE files in the package).
- Project: https://github.com/spotify/basic-pitch

### Basic Pitch model `nmp.onnx`
- File: `models/basic_pitch/nmp.onnx`.
- License: Apache-2.0 (spotify/basic-pitch), per `models/manifest.json`.
- Source: https://github.com/spotify/basic-pitch/blob/v0.4.0/basic_pitch/saved_models/icassp_2022/nmp.onnx

### beat_this 1.1.0 (git commit `b95c8ab0c58c2d9fcfd40508ae8dffbc05ac4f5c`)
- Used for: beat and downbeat tracking.
- License: MIT (package metadata and LICENSE file, Copyright (c) 2024 Institute of Computational
  Perception, JKU Linz, Austria).
- Project: https://github.com/CPJKU/beat_this

### beat_this checkpoint `final0.ckpt`
- File: `models/beat_this/final0.ckpt`.
- License: MIT (CPJKU/beat_this; code and published weights), per `models/manifest.json`.
- Source: https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt

### onnxruntime 1.32.0
- Used for: runs the Basic Pitch model.
- License: MIT.
- Project: https://onnxruntime.ai

### numpy 2.4.6
- Used for: numerical arrays throughout the pipeline.
- License: BSD-3-Clause, with bundled components under 0BSD, MIT, Zlib and CC0-1.0 (package metadata).

### soundfile 0.14.0 (Python wrapper)
- Used for: reading and writing mp3, wav, flac and ogg.
- License: BSD-3-Clause (package metadata).
- Project: https://github.com/bastibe/python-soundfile

### libsndfile (bundled in the soundfile wheel, `libsndfile_x64.dll`, version 1.2.2 per ADR-0001)
- Used for: the audio codecs behind soundfile.
- License: **LGPL-2.1** (the COPYING file in the wheel's `_soundfile_data` folder is the LGPL-2.1 text).
- Notes: the library is used unmodified as a shared library. Ship the licence text with the installer
  and keep the DLL replaceable. **Verify before release.**

### soxr 1.2.0
- Used for: high-quality resampling.
- License: LGPL-2.1-or-later (package metadata; COPYING.LGPL and LICENSE-libsoxr.txt in the package).
  **Verify before release** that the licence texts are included in the installer.

### setuptools 80.10.2 (pinned `<81`)
- Used for: `pkg_resources`, imported by resampy (a Basic Pitch dependency).
- License: MIT (package metadata).

### Starlette 1.10.0
- Used for: the local HTTP server.
- License: BSD-3-Clause (package metadata).

### uvicorn 0.56.0
- Used for: the ASGI server that runs Starlette.
- License: BSD-3-Clause (package metadata).

### pywebview 6.2.1
- Used for: the native window that hosts the UI (WebView2).
- License: BSD-3-Clause (package metadata).

### PyInstaller 6.22.3 (build tool, its bootloader is included in the output)
- Used for: packaging the app into `TabStudio.exe` and `tabstudio-worker.exe`.
- License: GPL-2.0-or-later with a special exception that allows distributing programs built with
  PyInstaller under any licence, including commercial ones (package metadata in the uv cache).

## Frontend (npm)

### @coderline/alphatab 1.9.0
- Used for: rendering the guitar TAB in the TAB view (player and cursor are our own code).
- License: MPL-2.0 (package `package.json` and LICENSE file).

### Bravura (music font, shipped inside alphaTab, copied to `frontend/public/font`)
- Used for: the music symbols of the TAB view.
- License: SIL Open Font License 1.1 (Bravura-OFL.txt in alphaTab's `dist/font`).

### @fontsource-variable/plus-jakarta-sans 5.3.1
- Used for: the interface font, served locally.
- License: OFL-1.1 (package `package.json` and LICENSE file).

### React 19.3.1 and react-dom 19.3.1
- Used for: the user interface.
- License: MIT (package `package.json` and LICENSE file).

## Microsoft components (not in the repository)

### Microsoft Edge WebView2 Runtime
- Used for: the window that hosts the UI. The installer checks for it and installs it from
  `packaging/assets/` only if the Evergreen bootstrapper is provided.
- License: Microsoft's WebView2 runtime terms. **Verify before release.**

### vcruntime140_threads.dll (Microsoft Visual C++ runtime)
- Used for: required by `torch_cpu.dll`. The PyInstaller spec copies it from `C:\Windows\System32`
  into the bundle, because a clean Windows does not have it (ADR-0002).
- License: Microsoft's redistribution terms for the Visual C++ runtime. **Verify before release.**

## Signalsmith Stretch 1.3.2 (time stretcher, vendored)

- Files: `frontend/src/audio/vendor/signalsmith-stretch/SignalsmithStretch.js` (WASM build, copied from
  the npm package `signalsmith-stretch` 1.3.2; provenance in the file header).
- Author: Geraint Luff / Signalsmith Audio Ltd.
- Source: https://signalsmith-audio.co.uk/code/stretch/
- License: MIT (declared in the package's `package.json`; the npm package ships no license file, the
  text below is the standard MIT license text).

```
MIT License

Copyright (c) Geraint Luff / Signalsmith Audio Ltd.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
