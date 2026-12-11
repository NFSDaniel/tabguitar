# progress.md — TabStudio

> Se citește la începutul fiecărei sesiuni, împreună cu `plan.md`. Regulile de actualizare sunt în `plan.md` §0.4.

## Stare curentă

- **Pasul curent:** 4. Spike A, împachetarea (nu a început; cere Windows Sandbox activat de utilizator)
- **Ultimul pas trecut:** 3. Generatorul de audio sintetic (PASS, 0 iterații de reparare; necomis, așteaptă commit-ul sesiunii părinte). Rămâne de confirmat de utilizator: ascultarea fixture-ului (`spikes/sync/public/fixture/guitar.flac` + `drums.flac`) sună a chitară + metronom.
- **Ultimul commit:** f44e863 (Pasul 2)
- **Sintetic (Pasul 3):** `backend/tests/support/synth.py` (`karplus_strong`, `click`, `distort`, `render(spec) -> (stems{guitar,drums}, truth)`); `python -m uv run --project backend python scripts/make_sync_fixture.py` regenerează determinist fixture-ul (180,5 s, 86 măsuri, 100→130 BPM). Fișierele fixture NU sunt în `.gitignore` (guitar.flac ~10 MB): decizie la commit.
- **Ce funcționează:** `tabstudio.paths` (căi dev/înghețat, suprascrieri prin `TABSTUDIO_DATA_DIR` / `TABSTUDIO_MODELS_DIR`, `configure_runtime_env`), `scripts/fetch_models.py` (idempotent, sha256 fixat, manifest), `tabstudio.models` (`load_demucs`, `basic_pitch_model_path`, `load_beat_tracker`, `ModelMissingError`), toate încărcate cu rețeaua blocată. Importul `tabstudio.models` nu importă torch.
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
  - Licența greutăților Basic Pitch nu e declarată separat; se folosește Apache-2.0 al pachetului (de revăzut la `THIRD_PARTY_NOTICES.md`). README-ul beat_this avertizează că unele date de antrenare sunt sub licențe Creative Commons limitate.
- **Decizii deschise (le decide utilizatorul):** niciuna.
- **Pregătiri ale utilizatorului:**
  - [x] Pasul 1: acord pentru instalarea `uv`.
  - [ ] Pasul 4: activarea funcției Windows „Windows Sandbox” (necesită admin și restart).
  - [ ] Pasul 22: 1–2 melodii mp3 rock cu chitară clară + TAB-ul lor cunoscut.

## ADR-uri

- [ADR-0001: Dependency pins and environment](docs/adr/0001-dependency-pins.md)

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
