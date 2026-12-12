# Architecture decision records

An ADR records one significant decision, its context and its consequences. The status below is
copied from each ADR file.

| ADR | Title | Status | Summary |
|---|---|---|---|
| [0001](0001-dependency-pins.md) | Dependency pins and environment | accepted (2026-12-11) | uv with a committed lockfile; torch, Demucs, Basic Pitch (ONNX only, no TensorFlow), beat_this pinned to a commit; libsndfile reads MP3 without FFmpeg. |
| [0002](0002-packaging.md) | Packaging with PyInstaller (onedir) | accepted (spike A, step 4) | PyInstaller `--onedir` works offline in Windows Sandbox, so the fallback to a portable Python is not needed; lists the bundling workarounds. |
| [0003](0003-time-stretcher.md) | Time stretcher: Signalsmith Stretch | accepted (spike B, step 5; confirmed by the user's listening test) | Signalsmith Stretch, bypassed at 1x, chosen over SoundTouch for positional accuracy, licence and CPU cost. |
| [0004](0004-cursor-sync.md) | Cursor sync: own cursor, `srcPosAudible`, tick source | accepted (spike B, step 5; confirmed by the user's listening test) | Own cursor instead of alphaTab sync points; audible-position correction of 2680 frames at Signalsmith speeds; `absolutePlaybackStart` as the tick source. |
| [0005](0005-local-http-server.md) | Local HTTP server between Python and the UI | accepted (spike B, step 5; the plan decision is confirmed) | Starlette server on 127.0.0.1 with COOP, COEP and CORP headers, instead of a JavaScript bridge, so audio and WASM work in the isolated page. |

## Notes

- ADR-0003 and ADR-0004 are marked accepted and confirmed by the listening test. The progress log
  (`progress.md`) still lists them as "pending listening confirmation"; that log is out of date, and the
  ADR text is the reference.
- ADR-0001's pin table does not yet list the later server and window dependencies (`starlette`,
  `uvicorn`, `httpx`, `pywebview`). They are pinned in `backend/pyproject.toml`.
