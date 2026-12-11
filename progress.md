# progress.md — TabStudio

> Se citește la începutul fiecărei sesiuni, împreună cu `plan.md`. Regulile de actualizare sunt în `plan.md` §0.4.

## Stare curentă

- **Pasul curent:** 4. Spike A, împachetarea: **tehnic terminat, în așteptarea verificării și a commit-ului** (sesiunea părinte). Pasul 5 nu a început.
- **Ultimul pas comis:** 3 (8614391). Fixture-ul sintetic confirmat de utilizator.
- **Spike A (Pasul 4):** PyInstaller `--onedir` rulează în Windows Sandbox (fără rețea, dist read-only): exe iese cu 0, Demucs + Basic Pitch + beat_this funcționează, `dist` 1,3 GB, pornire la rece ~10 s de importuri, separare 10 s ≈ 7 s, vârf memorie ≈ 1,26 GB. **Decizie: PyInstaller, Planul B nu e necesar** ([ADR-0002](docs/adr/0002-packaging.md)). Necesar: `vcruntime140_threads.dll` copiat manual; nu exclude `torch.testing`.
- **Sintetic (Pasul 3):** `backend/tests/support/synth.py`; `python -m uv run --project backend python scripts/make_sync_fixture.py` regenerează fixture-ul (`*.flac` ignorate de git).
- **Ce funcționează:** `tabstudio.paths`, `scripts/fetch_models.py` (idempotent), `tabstudio.models` (offline), generatorul sintetic, și spike-ul de împachetare.
- **Comenzi utile** (uv nu e în PATH; folosește `python -m uv`, sau adaugă `C:\Users\Daniel\AppData\Roaming\Python\Python311\Scripts` în PATH):
  - `python -m uv sync --project backend --locked`
  - `python -m uv run --project backend python scripts/check_env.py`
  - `python -m uv run --project backend python scripts/fetch_models.py` (descarcă/verifică modelele în `models/`)
  - `python -m uv run --project backend pytest -q` (cu slow) / `-m "not slow"`
  - `python -m uv run --project backend ruff check .` și `ruff format --check .`
- **Modele (în `models/`, ignorate de git; sha256 fixate în `scripts/fetch_models.py`):**
  - `demucs/5c90dfd2-34c22ccb.th` (htdemucs_6s, 55 MB) sha256 `34c22ccb381c6f9f…02ddd`, MIT; `demucs/htdemucs_6s.yaml` (copiat din pachetul demucs 4.0.1) sha256 `20740515127…f58`.
  - `beat_this/final0.ckpt` (81 MB) sha256 `8c328b45f59d8dd3…8331`, MIT (cod și greutăți, conform README).
  - `basic_pitch/nmp.onnx` (230 KB, copiat din pachetul basic-pitch 0.4.0) sha256 `2c3c1d144bfa61ad…a0ec`, Apache-2.0.
- **Dependențe instalate:** neschimbate față de Pasul 1 (vezi [ADR-0001](docs/adr/0001-dependency-pins.md)).
- **Probleme cunoscute / datorii:**
  - (din Pasul 1) `uv pip check` raportează doar lipsa intenționată a `tensorflow`; avertismente inofensive la importul Basic Pitch/resampy; torchaudio 2.11.1 cu torch 2.15.0 de urmărit la Spike A.
  - torch ≥ 2.6 încarcă implicit cu `weights_only=True`: checkpoint-ul demucs conține `HTDemucs` și `fractions.Fraction`, deci `load_demucs` le permite explicit prin `torch.serialization.safe_globals` (nu dezactivează verificarea). Dacă se schimbă versiunea demucs/torch, testul offline prinde problema.
  - Rulat din rădăcina repo-ului, pytest afișează `PytestUnknownMarkWarning: slow` (pyproject.toml e în `backend/`, nu în rădăcină); inofensiv, comanda din plan funcționează.
  - `fetch_models.py`: o descărcare întreruptă lasă un `*.tmp` (suprascris la rularea următoare); verificarea hash-ului se face după `os.replace`, cu ștergerea fișierului la nepotrivire. Acceptabil pentru un script de dezvoltare.
  - (Spike A) Fixture-ul sintetic nu e recunoscut ca chitară de Demucs (energia ajunge pe `bass`, stem-ul `guitar` e aproape mut): spike-ul dovedește că rulează, nu calitatea; calitatea se măsoară la Pasul 22. `torch_cpu.dll` apare de două ori în dist (~295 MB de recuperat la Pasul 38). Basic Pitch durează 9-22 s pe 10 s de audio (de profilat la Pasul 11). PyInstaller rulat cu `uv run --with`, nefixat în `pyproject.toml`.
  - Licența greutăților Basic Pitch nu e declarată separat; se folosește Apache-2.0 al pachetului (de revăzut la `THIRD_PARTY_NOTICES.md`). README-ul beat_this avertizează că unele date de antrenare sunt sub licențe Creative Commons limitate.
- **Decizii deschise (le decide utilizatorul):** niciuna.
- **Pregătiri ale utilizatorului:**
  - [x] Pasul 1: acord pentru instalarea `uv`.
  - [x] Pasul 4: Windows Sandbox activat, calculator repornit (confirmat).
  - [ ] Pasul 22: 1–2 melodii mp3 rock cu chitară clară + TAB-ul lor cunoscut.

## ADR-uri

- [ADR-0001: Dependency pins and environment](docs/adr/0001-dependency-pins.md)
- [ADR-0002: Packaging with PyInstaller (onedir)](docs/adr/0002-packaging.md)

## Checklist-uri manuale în curs

(niciunul)

## Jurnal

<!--
Format pentru o intrare (maximum ~10 rânduri):
### Pasul N: Titlu (AAAA-LL-ZZ) PASS, iterații: k
- Creat: …
- Modificat: …
- Dependențe: pachet==versiune, …
- Poarta: pytest N passed (M slow); ruff ok; criteriile pasului: …
- Decizii: … (ADR-NNNN)
- Commit: <hash scurt>
-->

### Pasul 1: Scheletul repo-ului, mediul Python, lockfile (2026-12-11) PASS, iterații: 0 reparări (2 corecturi în timpul execuției)
- Creat: `.gitignore`, `LICENSE` (MIT), `README.md`, `backend/pyproject.toml`, `backend/uv.lock`, `backend/tabstudio/{__init__,__main__}.py`, `backend/tests/test_smoke.py`, `scripts/check_env.py`, `docs/adr/0001-dependency-pins.md`. În plus (nelistate): `ruff.toml` (config unică ruff pentru `backend/` și `scripts/`) și `.gitattributes` (LF).
- Dependențe: vezi ADR-0001. Adăugate față de listă: `onnxruntime` (explicit), `setuptools<81` (resampy cere `pkg_resources`), override care elimină `tensorflow` cerut de basic-pitch.
- uv: `irm … | iex` a fost blocat de sistemul de permisiuni; instalat prin `pip install --user uv` (0.13.14).
- Poarta: G1 pytest 1 passed; G2 ruff check + format OK; G3 după ștergerea `.venv`: `uv sync --locked` + `check_env.py` ies cu 0 ((a) CPU, (b) fără TF, (c) MP3 OK, (d) importuri OK, inclusiv submodule), Basic Pitch ONNX a detectat corect un A3 sintetic, fără `tensorflow` în `sys.modules`; `uv pip check`: doar incompatibilitatea tensorflow așteptată (vezi probleme cunoscute).
- Decizii: ADR-0001. Lecție: `check_env` importa doar pachetele de top și nu prindea `pkg_resources` lipsă; acum importă și submodulele folosite de pipeline.
- Commit: — (în așteptare)

### Pasul 2: Căi, descărcarea modelelor, încărcare offline (2026-12-11) PASS, iterații: 0 reparări (1 corectură de orchestrator)
- Creat: `backend/tabstudio/paths.py`, `backend/tabstudio/models.py`, `scripts/fetch_models.py`, `backend/tests/test_paths.py` (16 teste), `backend/tests/test_models_offline.py` (4 rapide + 1 slow). Modificat: `progress.md`. `models/` (ignorat de git) conține modelele și `manifest.json`.
- Dependențe: nicio schimbare. Modele: vezi „Stare curentă”.
- Poarta: pytest 22 passed (cu slow, de două ori, fără flakiness); ruff check + format OK; `fetch_models.py` a doua rulare: doar `[ok]`, mtime-uri neschimbate; test offline (connect blocat, TORCH_HOME gol rămas gol) trece; `models/` ignorat; manifest cu licențe, sha256 verificate cu `sha256sum`. Verificator Sonnet: PASS.
- Decizii: Haiku a scris paths/models/teste; `fetch_models.py` scris de orchestrator. Corectură: `load_demucs` pica pe `weights_only` (torch 2.15), rezolvat cu `safe_globals([HTDemucs, Fraction])`. Fișierele yaml demucs și `nmp.onnx` se copiază din pachetele instalate, nu se descarcă.
- Commit: — (în așteptare)

### Pasul 3: Generatorul de audio sintetic (2026-12-11) PASS, iterații: 0 reparări
- Creat: `backend/tests/support/{__init__,synth}.py`, `backend/tests/test_synth.py` (13 teste), `scripts/make_sync_fixture.py`, fixture în `spikes/sync/public/fixture/` (`guitar.flac`, `drums.flac`, `beats.json`, `song.alphatex`). Modificat: `progress.md`.
- Dependențe: nicio schimbare.
- Poarta: pytest 35 passed (cu slow); ruff check + format OK; fixture determinist (hash-uri identice la a doua rulare), 44,1 kHz stereo PCM_24, 180,51 s, bătăi strict crescătoare 100→129,9 BPM, 86 măsuri alphaTex cu suma duratelor corectă, onset-uri aliniate cu grila. Verificator Sonnet: PASS.
- Decizii: excitația Karplus-Strong e zgomot integrat de două ori și detrendat (zgomotul uniform simplu dădea vârf FFT pe armonice); documentat în docstring. Fixture-ul nu e ignorat de git (~11,6 MB).
- Rămas: utilizatorul ascultă fixture-ul și confirmă (chitară + metronom).
- Commit: — (în așteptare)

### Pasul 4: Spike A, împachetarea (2026-12-11) PASS (poarta spike: G3; G4/G7 relaxate), iterații: 0 repară, 3 builduri
- Creat: `spikes/packaging/{spike_worker.py,spike.spec,sandbox.wsb,README.md}`, `docs/adr/0002-packaging.md`. În plus (nelistate): `spikes/packaging/{prepare_inputs.py,prepare_dist.py,run_in_sandbox.ps1,.gitignore}`. Ignorate de git: `dist/`, `build/`, `sandbox_out/`, `_out/`, `build.log`; `input_10s.wav` (2,6 MB) rămâne ca intrare.
- Dependențe: PyInstaller doar prin `uv run --with` (nefixat).
- Poarta: ruff OK; pornire: 34 passed (non-slow); Sandbox: exe exit 0 de două ori, `network_reachable: false`, 66 note, 31 bătăi / 17 downbeat-uri, `guitar.wav` scris (stem aproape mut, vezi probleme cunoscute).
- Decizii: PyInstaller, nu Planul B (ADR-0002). Eșec Sandbox #1: `vcruntime140_threads.dll` lipsă, rezolvat în spec; build #1: `torch.testing` exclus din greșeală.
- Commit: — (în așteptare)
