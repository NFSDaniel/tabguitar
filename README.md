# TabStudio

TabStudio is a Windows desktop app that turns an mp3 or wav recording of a rock song into a guitar
tablature (TAB) draft, entirely on your own computer and without an internet connection.

You load a song. AI separates the instruments (stems), transcribes the guitar into TAB, and a
player shows a cursor moving along the TAB in sync with the audio. You can slow the song to 0.75x
or 0.5x without changing its pitch, mute or solo individual tracks, and export the TAB as a Guitar
Pro `.gp` file to correct it in TuxGuitar or MuseScore.

**Status: work in progress.** Version 0.1.0 has not been published yet.

<!-- TODO-SCREENSHOT -->

## Why it exists

Learning a song by ear is slow, and most online TABs are community guesses. TabStudio gives a
starting point you can check against the recording:

- **Offline.** Audio, models and the user interface all run locally. Nothing is uploaded.
- **Separated stems.** Guitar is transcribed from its own stem (Demucs `htdemucs_6s`), not from the full mix.
- **Practice player.** A cursor follows the TAB, with 0.5x, 0.75x and 1x speed and a Mute/Solo mixer.
- **Editable output.** The `.gp` export opens in TuxGuitar or MuseScore.

The target is electric rock guitar, often distorted. The TAB is a good draft, not an official
transcription.

## Features

- Import an mp3 or wav (also flac and ogg), with title, artist, tuning and guitar source options.
- Progress reporting during import, with cancel. Results are cached, so re-importing a song is fast.
- "My songs" library with search, reopen and delete.
- Player with play/pause, seek, click-to-seek on a TAB note, and 0.5x / 0.75x / 1x speed without pitch change.
- Mixer with Mute, Solo and volume for guitar, vocals, bass, drums, rest (piano and other) and click.
- Export to Guitar Pro `.gp`.
- Settings for audio latency offset and default tuning.
- Help window with "Copy diagnostics" for bug reports.

See the [user guide](docs/01-guide-en.md) for details.

## Download and install

1. Open the **GitHub Releases** page of this repository.
2. Download `TabStudio-Setup-x.y.z.exe` (for example `TabStudio-Setup-0.1.0.exe`).
3. Run it. The installer is per-user: it installs to your local app folder and does **not** need
   administrator rights. It can add a desktop icon and a Start menu entry.

To uninstall, use Windows "Installed apps". The uninstaller asks whether to delete your song
library and settings; the default is to keep them.

**Windows SmartScreen warning.** The installer is not code-signed (the build has no signing step),
so Windows may show "Windows protected your PC". Click **More info**, then **Run anyway**. Only do
this for an installer you downloaded from this repository's official Releases page.

## How it works

```
 TabStudio.exe  (UI process, light, does NOT load torch)
 ┌──────────────────────────────────────────────────────────────────┐
 │ app.py ──► server.py  (Starlette + uvicorn, 127.0.0.1:<port>,    │
 │             token)     /        frontend (React + alphaTab)      │
 │                        /api/*   library, import, jobs, settings   │
 │                        /api/jobs/*/events  (SSE progress)         │
 │                        /media/* stems (.flac), song.alphatex      │
 │ pywebview (WebView2) opens http://127.0.0.1:<port>/?t=<token>     │
 │ jobs.py ── subprocess ──► tabstudio-worker.exe process <file>     │
 └───────────────────────────────┬──────────────────────────────────┘
                                 │ stdout: one JSON object per line
                                 ▼
 tabstudio-worker.exe  (AI process: Demucs, Basic Pitch, beat_this)
 ┌──────────────────────────────────────────────────────────────────┐
 │ decode → separate → transcribe_raw → beats → build_song           │
 │ (expensive stages are cached; build_song always runs)             │
 └──────────────────────────────────────────────────────────────────┘

 Player: stems → one AudioWorklet (per-track gains → sum → Signalsmith Stretch)
         playback position → beat map → TAB position → cursor
```

Two processes keep the interface responsive: a crash or cancel in the AI worker does not take
down the window. The full design is in the [deep dive](docs/04-deep-dive-en.md) and
[how it works](docs/03-how-it-works-en.md).

## Evaluation

Measurements are in [docs/evaluation.md](docs/evaluation.md). The numbers below are **synthetic**:
the guitar audio is generated, written directly as the guitar stem (bypassing Demucs), and measures
only the downstream algorithms. **They do not validate source separation or real-guitar quality.**
Real-guitar validation is pending.

| Synthetic fixture | Note F1 after cleanup | Beat F-measure | String/fret accuracy, full pipeline |
|---|---|---|---|
| Clean notes (single-note melody) | 1.0000 (threshold >= 0.90) | 1.0000 (>= 0.90) | 1.0000 |
| Distorted power-chord riff | 0.7326 (>= 0.70) | 0.9697 (>= 0.90) | 0.6562 |
| Tempo ramp 100 to 130 BPM | 0.8205 | 1.0000 (>= 0.90) | 0.9583 |

## Limitations

- **Draft, not official TAB.** Expect errors in notes, rhythm and fingering. Correct the export in TuxGuitar or MuseScore.
- **CPU only.** There is no GPU support. The planned estimate is 3 to 20 minutes per song, depending on the PC (not yet measured on a clean PC).
- **Maximum song length: 10 minutes** (600 seconds). Longer files are rejected with `too_long`.
- **Time signatures:** 4/4 and 3/4 only, one time signature per song.
- **Tunings:** standard, Eb and Drop D.
- **Platform:** Windows 10/11, x64. Minimum 8 GB RAM and about 3 GB of free disk space.
- **Language:** the interface is English only.
- **WebView2:** the app needs the Microsoft Edge WebView2 Runtime. The installer checks for it; it
  installs it only if the WebView2 bootstrapper was included in the build.
- Large download and install size: the unpacked app folder was 1.29 GB before the duplicate `torch_cpu.dll` was removed by the build script. The final folder and installer sizes are not yet measured.

## Build from source

Prerequisites:

- Windows 10/11 x64
- Python 3.11 (the project requires `==3.11.*`)
- [uv](https://docs.astral.sh/uv/), run as `python -m uv` (it is not assumed to be on `PATH`)
- Node.js 22
- [Inno Setup 6](https://jrsoftware.org/isinfo.php) (only to build the installer)

Commands, from the repository root:

```
python -m uv sync --project backend --locked
python -m uv run --project backend python scripts/fetch_models.py   # downloads and checks the AI models into models/
npm ci --prefix frontend
npm run build --prefix frontend
python -m uv run --project backend python -m tabstudio.app          # run the app from source
```

`scripts/fetch_models.py` downloads the models and verifies each file's sha256 against
`models/manifest.json`. The models are not stored in git.

To build the distributable folder and the installer:

```
powershell -ExecutionPolicy Bypass -File scripts\build.ps1           # produces dist\TabStudio
ISCC.exe packaging\installer.iss                                    # produces dist\TabStudio-Setup-0.1.0.exe
```

Use `-SkipFrontend` or `-SkipModels` with `build.ps1` to skip those steps when they are already done.

### Tests and checks

```
python -m uv run --project backend pytest -q                        # all tests, including slow model tests
python -m uv run --project backend pytest -q -m "not slow"         # fast tests only
python -m uv run --project backend ruff check .
python -m uv run --project backend ruff format --check .
npm test --prefix frontend
npm run lint --prefix frontend
npm run typecheck --prefix frontend
```

## Documentation

- [User guide](docs/01-guide-en.md): installing, importing, the player, settings, troubleshooting
- [How it works](docs/03-how-it-works-en.md): a non-technical tour of the pipeline
- [Deep dive](docs/04-deep-dive-en.md): architecture, security, cache, audio engine, packaging, testing
- [Architecture decision records](docs/adr/README.md)
- [Evaluation](docs/evaluation.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## License

TabStudio is released under the [MIT License](LICENSE). Third-party components keep their own
licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
