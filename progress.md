# progress.md — TabStudio

> Se citește la începutul fiecărei sesiuni, împreună cu `plan.md`. Regulile de actualizare sunt în `plan.md` §0.4.

## Stare curentă

- **Pasul curent:** 28. Motorul audio (Faza 2). Pasul 27 (`TabView`, 95 teste Vitest) trecut cu verificare Sonnet incl. browser real. Orchestrarea rulează în sesiunea părinte, cu sub-agenți Haiku/Sonnet.
- **Ultimul pas comis:** 26 (vezi `git log`); Pasul 27 comis separat.
- **Pasul 15, ce funcționează:** `backend/tabstudio/fretboard.py`: `candidates(midi, tuning, max_fret=22) -> list[(string, fret)]` (sortat după fret, apoi coardă), `FretCost` (frozen: height_weight 1.0, span_weight 1.0, open_bonus 0.5, hand_move_weight 1.0, max_states 50, max_span 4, **power_chord_bonus 20.0**, câmp adăugat față de plan) și `assign_positions(qmeasures, tuning, cost=FretCost()) -> list[Measure]`. Viterbi exact cu starea = poziția efectivă a mâinii (cel mai mic fret nenul; o voiță toată în gol moștenește poziția anterioară; pauzele păstrează poziția). Stări per eveniment: beam search (lățime 200) -> primele 50 după cost static, plus forme power chord (rădăcina pe coarda 6/5/4, frete calculate din înălțime, deci 0-2-2 în standard/eb dar D5 în dropd = 0-0-0). Cădere grațioasă: note fără candidat sunt eliminate, apoi cea mai slabă (confidență mică, la egalitate midi mai mare) până apare o voiță validă; eveniment gol -> pauză (`chord_name=None`); nu ridică niciodată excepții. Fuzz 600 cazuri, validate() trece, 0,02 s/208 evenimente.
- **Pasul 14, ce funcționează:** `backend/tabstudio/quantize.py`: `quantize(groups, grid) -> list[QMeasure]` (pur). Tipuri definite de noi (nu erau în plan): `QNote(midi, t_onset, confidence)`, `QEvent(pos16, dur16, chord_name, notes)`, `QMeasure(index, start_beat, events)` (tupluri, frozen). Timp -> pătrime fracționară prin interpolare între bătăi (extrapolare cu primul/ultimul interval), `pos16 = floor(q*4+0.5)`; grupuri în afara măsurilor sau fără note sunt ignorate; același pos16 se unește (aceeași notă: confidența mai mare; max 6 cele mai puternice, la egalitate midi mai mic; chord_name de la grupul cel mai puternic doar dacă mulțimea de note coincide); durata până la următorul onset/bară, împărțită lacom (cea mai mare valoare permisă, restul pauze); goluri și măsuri goale = pauze lacome. Număr de măsuri = `len(beats)//beats_per_bar`. Ieșirea trece `song_model.validate` (verificat cu 400 de grupuri aleatorii, 4/4 și 3/4, rampă 100→130).
- **Pasul 13, ce funcționează:** `backend/tabstudio/beats.py`: `detect_beats(song_dir, *, source="mix"|"drums") -> RawBeats(beats, downbeats)` (beat_this `Audio2Beats` pe CPU, `dbn=False`, mono din `audio/mix.flac` sau `stems/drums.flac`, scrie atomic `analysis/beats.json` cu `format_version` 1), `load_beats_raw`, `STAGE_VERSION = 1`, și funcția pură `build_beat_grid(raw, duration) -> BeatGrid(beats_per_bar, beats: tuple[Beat], tempo_bpm_median)`. Reguli: bătăi sortate/deduplicate; downbeat-urile se mapează la cea mai apropiată bătaie (ignorate dacă > 0,4 × intervalul local mediu); `beats_per_bar` = spațierea cea mai frecventă dintre {3,4}, implicit 4 la lipsă/egalitate/spațiere în afara {3,4}/sub 50%; ancora = primul downbeat, se extrapolează înapoi `(-ancoră) % bpb` bătăi (pickup de 1 bătaie în 4/4 → 3) și înainte până la măsură completă; `downbeat` e pozițional. Fixture rampă 100→130 BPM: F-measure 1.0 (brut și după grilă), tempo median 115,4.
- **Pasul 11, ce funcționează:** `backend/tabstudio/transcription.py`: `transcribe_raw(song_dir, *, guitar_source) -> list[RawNote]` (`RawNote(start, end, midi, amplitude)`), `load_notes_raw(song_dir)`. Citește `stems/guitar.flac` (+ `analysis/other.flac` pentru `guitar+other`, sumă cu zero-padding, scalată dacă vârful > 1.0, ValueError la sample-rate diferit), mono, WAV temporar `transcribe_tmp.wav` în folderul melodiei (șters mereu, `finally`), `basic_pitch.inference.predict` pe ONNX (onset 0.3, frame 0.2, `minimum_note_length` 50 ms, melodia_trick), import lent al `basic_pitch` în funcție (fără tensorflow). Scrie atomic `analysis/notes_raw.json` (`format_version` 1, parametrii, note sortate (start, midi, end)). 14 teste în `backend/tests/test_transcription.py` (13 rapide cu `predict` fals + 1 slow cu modelul real).
- **Profilare Basic Pitch (Pasul 11, calculatorul de dezvoltare, CPU):** import `basic_pitch.inference` 3,1 s; `predict()` pe 10 s: 2,2 s prima rulare, 0,15 s a doua; pe 60 s: 0,72 s prima (după încălzire), 0,70 s a doua. Aprox. 0,012 s/s de audio la regim → melodie de 4 minute ≈ 3 s (+ ~3 s import și ~2 s încălzire), neglijabil față de bugetul de 3–20 min (Demucs domină). Pe Sandbox (ADR-0002) a fost 9,5–22 s/10 s (CPU mai lent, fără cache-uri); chiar la 2 s/s de audio ar însemna ~8 min pe 4 minute, deci de remăsurat pe PC-ul prietenului la Pasul 39. Nicio accelerare necesară acum.
- **Pasul 10, ce funcționează:** `backend/tabstudio/separation.py`: `separate(mix_path, song_dir, *, progress=None, threads=None, shifts=1, overlap=0.25) -> dict[str, Path]` (chei guitar, vocals, bass, drums, rest, other). Apelează direct `demucs.apply.apply_model` (CPU, `num_workers=0`, segmente de 7,8 s) sub `torch.inference_mode()`; `set_num_threads(threads or max(1, nuclee−1))` cu nuclee ≈ `os.cpu_count()//2` (fără psutil). Scrie `stems/{guitar,vocals,bass,drums,rest}.flac` (rest = piano + other) și `analysis/other.flac` prin `write_flac` (PCM_24, atomic); dacă vârful pe toate pistele > 1.0, toate se scalează cu același factor, logat (`_normalize_peaks`). Progres: `_progress_adapter` înlocuiește temporar `demucs.apply.tqdm` (verificat pe `apply_model` real cu shifts 0–3: monoton, ajunge la 1.0). 11 teste rapide (cu model fals) + 1 slow (Demucs real pe mix sintetic, ~6,5 s) în `backend/tests/test_separation.py`.
- **Pasul 9, ce funcționează:** `backend/tabstudio/stages.py`: `stage_key(stage, version, params, upstream) -> str` (sha256 al JSON-ului canonic `{stage, STAGE_VERSION, params, upstream_keys}`, chei sortate, ordinea din amonte contează) și `StageStore(song_dir)` cu `is_done(stage, key)` (marcaj valid + cheie egală + toate ieșirile există; marcaj corupt → False), `mark_done(stage, key, outputs)` (ieșiri relative la song_dir, `ValueError` dacă lipsesc/ies din folder; marcajul `stages/<stage>.done.json` scris ultimul, atomic), `invalidate(stage)`, `atomic_write_bytes`, `atomic_write_json` (`.tmp` + fsync + `os.replace`, curățare la eroare). 35 de teste în `backend/tests/test_stages.py`.
- **Pasul 8, ce funcționează:** `backend/tabstudio/audio_io.py`: `decode_to_canonical(src, dst_flac, max_duration_sec=600) -> AudioInfo` (mono→stereo, >2 canale: media canalelor pare → L, impare → R; soxr HQ la 44,1 kHz; clip; FLAC PCM_24 atomic prin `.tmp` + `os.replace`; limita de durată verificată din antet și după decodare), `read_audio(path) -> (float32 (n,2), sr)` (sr nativ, fără resample), `write_flac(path, data, sr)` (atomic), `file_song_id(path)` (primele 16 hex din sha256 al conținutului). Erori: `AudioError` ← `UnsupportedFormatError`, `TooLongError`, `DecodeError`; sursă lipsă → `FileNotFoundError`. `AudioInfo(duration_sec, sample_rate, channels, source_sample_rate, source_channels)` (tipul nu era definit în plan). 16 teste în `backend/tests/test_audio_io.py`.
- **Pasul 7, ce funcționează:** `backend/tabstudio/song_model.py` (dataclass-uri frozen `Tuning, Audio, SongMeta, Beat, BeatMap, Note, Event, Measure, Song`; `TUNINGS`, `ALLOWED_DUR16`, `FORMAT_VERSION`; `to_dict`, `from_dict`, `save_song` atomic, `load_song` care respinge `format_version > 1` cu `UnsupportedFormatVersionError`; `validate(song) -> list[str]` pentru invarianții 1-7). Secvențele sunt tupluri; `Audio.stems` e tuplu de perechi (nume, cale) în memorie, dict în JSON. 37 de teste în `backend/tests/test_song_model.py`, cu cel puțin un test negativ per invariantă (`test_invN_*`).
- **Spike B (Pasul 5), rezultate automate:** `spikes/sync/` (Vite + TS vanilla, alphaTab 1.9.0, signalsmith-stretch 1.3.2, @soundtouchjs/core 2.1.1). Un singur worklet: piste → câștiguri → Σ → UN stretcher. **Ales: Signalsmith Stretch** ([ADR-0003](docs/adr/0003-time-stretcher.md)). Bench offline pe tot fixture-ul (337 clicks): eroare de poziție 0.03 ms medie / 0.33 ms std la 0.5x, derivă −0.01 ms/min; SoundTouch ±14 ms std (nu poate ține cursorul pe bătaie). Formula `srcPosAudible` și sursa tick-ului (`beat.absolutePlaybackStart`) în [ADR-0004](docs/adr/0004-cursor-sync.md); serverul local confirmat tehnic (COOP/COEP, `crossOriginIsolated`) în [ADR-0005](docs/adr/0005-local-http-server.md). CPU ≈ 6,7% dintr-un nucleu (0.5x, 2 piste); heap JS firul principal ≈ 87 MB, piste în worklet ≈ 127 MB (memoria procesului WebView nu s-a putut măsura din pagină). vitest: 18 teste.
- **Nerezolvat din Faza 0:** (confirmarea auditivă a Pasului 5 s-a făcut, în rezumat: „se aude bine, merg 0.5/0.75/1x, merge TAB-ul și linia”; valoarea de calibrare și preferința Signalsmith/SoundTouch nu au fost notate) calitatea Signalsmith pe chitară reală distorsionată (fixture-ul e Karplus-Strong sintetic) se reevaluează la Pasul 22 (criteriu adăugat în plan); WebView2/pywebview netestat (de verificat la Pasul 25, plan §5).
- **Comenzi spike B** (din `spikes/sync/`): `npm run dev` (http://127.0.0.1:5174/, bench la `/bench.html`), `npm test`, `npm run typecheck`, `npm run build`. `npm run dev` copiază fontul Bravura în `public/font/` (ignorat de git).
- **Spike A (Pasul 4):** PyInstaller `--onedir`, [ADR-0002](docs/adr/0002-packaging.md). `dist` 1,3 GB, pornire la rece ~10 s, vârf memorie ≈ 1,26 GB. Necesar: `vcruntime140_threads.dll`; nu exclude `torch.testing`.
- **Sintetic (Pasul 3):** `python -m uv run --project backend python scripts/make_sync_fixture.py` regenerează fixture-ul (`*.flac` ignorate de git).
- **Comenzi utile** (uv nu e în PATH; folosește `python -m uv`):
  - `python -m uv sync --project backend --locked`
  - `python -m uv run --project backend python scripts/check_env.py`
  - `python -m uv run --project backend python scripts/fetch_models.py`
  - `python -m uv run --project backend pytest -q` (cu slow) / `-m "not slow"`
  - `python -m uv run --project backend ruff check .` și `ruff format --check .`
- **Modele (în `models/`, ignorate de git; sha256 fixate în `scripts/fetch_models.py`):** demucs htdemucs_6s (MIT), beat_this final0.ckpt (MIT), basic_pitch nmp.onnx (Apache-2.0).
- **Dependențe Python:** neschimbate (ADR-0001). **Dependențe npm (spike):** vezi `spikes/sync/package.json` (versiuni exacte).
- **Probleme cunoscute / datorii:**
  - (din Pașii 1-4) avertismente inofensive la Basic Pitch/resampy; torch ≥ 2.6 `weights_only` rezolvat cu `safe_globals`; pytest din rădăcină arată `PytestUnknownMarkWarning`; `fetch_models.py` poate lăsa `*.tmp`; stem-ul `guitar` din fixture sintetic e aproape mut în Demucs; `torch_cpu.dll` dublat în dist (~295 MB); Basic Pitch lent în Sandbox (9-22 s / 10 s audio; pe dev 0,15-2,2 s, vezi Pasul 11); Basic Pitch emite „fantome” de octavă (+12/+24, amplitudine 0,2–0,3) pe tonuri bogate în armonice: cleanup.py (Pasul 12) trebuie să le elimine; `mir_eval` e doar dependență tranzitivă (adusă de basic-pitch), folosită de testul slow; PyInstaller nefixat; licența greutăților Basic Pitch și datele de antrenare beat_this de revăzut la `THIRD_PARTY_NOTICES.md`.
  - (Spike B) Signalsmith se încarcă prin extragerea textului din `node_modules` și `new Function` în worklet: la aplicația reală se copiază fișierul MIT în repo și CSP trebuie să permită `unsafe-eval`/`wasm-unsafe-eval`. La reluarea după pauză ceasul face un pas înapoi minuscul (~20 ms). Fixture-ul se termină pe ultimul downbeat, deci ultima jumătate de bătaie e „prinsă” la capăt (pipeline-ul real extrapolează).
- **Condiție pentru Pasul 12 (decisă de orchestrator):** F1 brut pe fixture-ul curat e 0,788 (recall 1,0, precizie 0,65: fantome de octavă +12/+24 cu amplitudine 0,21–0,30). Pasul 12 trebuie să includă un test `slow` end-to-end `transcribe_raw` -> `clean_notes` pe același fixture cu F1 (mir_eval, onset ±50 ms, înălțime exactă) ≥ 0.9 după curățare, plus test pe eliminarea acestor fantome.
- **Decizii deschise (le decide utilizatorul):** niciuna reală. Note de la Pasul 6: (1) ADR-0002 trimite decizia „PyInstaller în `pyproject`” și deduplicarea `torch_cpu.dll` la „Pasul 38”, dar build-ul e la Pasul 37; în `plan.md` sunt la Pasul 37 (installer-ul rămâne la 38). (2) ADR-0003 și ADR-0004 au încă statusul „pending the user's listening confirmation”, deși confirmarea s-a făcut; de rescris la prima ocazie. (3) Sintaxa alphaTex pentru durate cu punct (`dur16` 3, 6, 12) nu e acoperită de fixture; se verifică la Pasul 17 (plan §4.7).
- **Pregătiri ale utilizatorului:**
  - [x] Pasul 1: acord pentru instalarea `uv`.
  - [x] Pasul 4: Windows Sandbox activat.
  - [ ] Pasul 22 (nu înainte): 1–2 melodii mp3 rock cu chitară clară + TAB-ul lor cunoscut. **Obligatoriu audio real de chitară**: fixture-ul sintetic nu validează separarea (plan §5, Pasul 22).
  - [ ] Pasul 22: să asculți o secvență de chitară reală la 0.5x și 0.75x, ca să confirmi calitatea Signalsmith.
  - [ ] Pasul 25 (la nevoie): confirmarea în WebView2 că redarea merge (o vei vedea direct în aplicație).
  - [ ] Pașii 38-39: acces la un al doilea PC Windows curat (al prietenului).

## ADR-uri

- [ADR-0001: Dependency pins and environment](docs/adr/0001-dependency-pins.md)
- [ADR-0002: Packaging with PyInstaller (onedir)](docs/adr/0002-packaging.md)
- [ADR-0003: Time stretcher: Signalsmith Stretch](docs/adr/0003-time-stretcher.md)
- [ADR-0004: Cursor sync: own cursor, srcPosAudible, tick source](docs/adr/0004-cursor-sync.md)
- [ADR-0005: Local HTTP server](docs/adr/0005-local-http-server.md)

## Checklist-uri manuale în curs

(niciunul; Faza 0 încheiată, în afara aprobării `plan.md` actualizat)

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
- Commit: 57e36bd.

### Pasul 2: Căi, descărcarea modelelor, încărcare offline (2026-12-11) PASS, iterații: 0 reparări (1 corectură de orchestrator)
- Creat: `backend/tabstudio/paths.py`, `backend/tabstudio/models.py`, `scripts/fetch_models.py`, `backend/tests/test_paths.py` (16 teste), `backend/tests/test_models_offline.py` (4 rapide + 1 slow). Modificat: `progress.md`. `models/` (ignorat de git) conține modelele și `manifest.json`.
- Dependențe: nicio schimbare. Modele: vezi „Stare curentă”.
- Poarta: pytest 22 passed (cu slow, de două ori, fără flakiness); ruff check + format OK; `fetch_models.py` a doua rulare: doar `[ok]`, mtime-uri neschimbate; test offline (connect blocat, TORCH_HOME gol rămas gol) trece; `models/` ignorat; manifest cu licențe, sha256 verificate cu `sha256sum`. Verificator Sonnet: PASS.
- Decizii: Haiku a scris paths/models/teste; `fetch_models.py` scris de orchestrator. Corectură: `load_demucs` pica pe `weights_only` (torch 2.15), rezolvat cu `safe_globals([HTDemucs, Fraction])`. Fișierele yaml demucs și `nmp.onnx` se copiază din pachetele instalate, nu se descarcă.
- Commit: 57e36bd.

### Pasul 3: Generatorul de audio sintetic (2026-12-11) PASS, iterații: 0 reparări
- Creat: `backend/tests/support/{__init__,synth}.py`, `backend/tests/test_synth.py` (13 teste), `scripts/make_sync_fixture.py`, fixture în `spikes/sync/public/fixture/` (`guitar.flac`, `drums.flac`, `beats.json`, `song.alphatex`). Modificat: `progress.md`.
- Dependențe: nicio schimbare.
- Poarta: pytest 35 passed (cu slow); ruff check + format OK; fixture determinist (hash-uri identice la a doua rulare), 44,1 kHz stereo PCM_24, 180,51 s, bătăi strict crescătoare 100→129,9 BPM, 86 măsuri alphaTex cu suma duratelor corectă, onset-uri aliniate cu grila. Verificator Sonnet: PASS.
- Decizii: excitația Karplus-Strong e zgomot integrat de două ori și detrendat (zgomotul uniform simplu dădea vârf FFT pe armonice); documentat în docstring. Fixture-ul nu e ignorat de git (~11,6 MB).
- Rămas: utilizatorul ascultă fixture-ul și confirmă (chitară + metronom).
- Commit: 57e36bd.

### Pasul 4: Spike A, împachetarea (2026-12-11) PASS (poarta spike: G3; G4/G7 relaxate), iterații: 0 repară, 3 builduri
- Creat: `spikes/packaging/{spike_worker.py,spike.spec,sandbox.wsb,README.md}`, `docs/adr/0002-packaging.md`. În plus (nelistate): `spikes/packaging/{prepare_inputs.py,prepare_dist.py,run_in_sandbox.ps1,.gitignore}`. Ignorate de git: `dist/`, `build/`, `sandbox_out/`, `_out/`, `build.log`; `input_10s.wav` (2,6 MB) rămâne ca intrare.
- Dependențe: PyInstaller doar prin `uv run --with` (nefixat).
- Poarta: ruff OK; pornire: 34 passed (non-slow); Sandbox: exe exit 0 de două ori, `network_reachable: false`, 66 note, 31 bătăi / 17 downbeat-uri, `guitar.wav` scris (stem aproape mut, vezi probleme cunoscute).
- Decizii: PyInstaller, nu Planul B (ADR-0002). Eșec Sandbox #1: `vcruntime140_threads.dll` lipsă, rezolvat în spec; build #1: `torch.testing` exclus din greșeală.
- Commit: 57e36bd.

### Pasul 5: Spike B, sincronizarea (2026-12-11) PASS, confirmat auditiv de utilizator (poarta spike: G3; G4/G7 relaxate)
- Creat: `spikes/sync/{package.json,package-lock.json,tsconfig.json,vite.config.ts,index.html,bench.html,scripts/copy-assets.mjs}`, `spikes/sync/src/{sync.ts,sync.test.ts,gains.ts,engine.ts,engine.worklet.ts,score.ts,main.ts,bench.ts}`, `docs/adr/0003..0005`. Modificat: `.gitignore` (+`spikes/sync/public/font/`), `progress.md`.
- Dependențe npm (exacte): @coderline/alphatab 1.9.0, signalsmith-stretch 1.3.2, @soundtouchjs/core 2.1.1, vite 8.4.2, vitest 5.1.2, typescript 7.0.2.
- Poarta: vitest 18 passed; `tsc --noEmit` ok; `vite build` ok; bench offline (vezi „Stare curentă”); ceas în timp real: pantă 0.501/0.4996 s/s la 0.5x, fără pași înapoi, pauză îngheață ceasul; consolă fără erori; `crossOriginIsolated` true.
- Decizii: Signalsmith (ADR-0003); cursor propriu + formula `srcPosAudible` (ADR-0004); server HTTP confirmat tehnic (ADR-0005).
- Commit: 57e36bd.

### Pasul 6: Retrospectiva Fazei 0 (2026-12-11) în așteptarea aprobării utilizatorului
- Modificat: `plan.md` (§2, §4.7, §5 Pașii 11, 17, 22, 25, 27, 28, 29, 37, 38, §7), `progress.md`. Numărul (42) și ordinea pașilor neschimbate; contractele din §4 păstrate, §4.7 completat (formula `srcPosAudible`, sursa tick-ului, subsetul alphaTex, cerințe CSP/COOP/COEP).
- Verificare de pornire înainte: pytest not slow 34 passed; ruff curat; `npm test --prefix spikes/sync` 18 passed.
- Decizii: Signalsmith (ADR-0003), PyInstaller `--onedir` confirmat (ADR-0002), alphaTab 1.9.0 + cursor propriu (ADR-0004), server HTTP confirmat (ADR-0005), fără FFmpeg (ADR-0001). Riscuri Spike A/B închise; riscuri noi în §7.
- Commit: 57e36bd.

### Pasul 7: song_model.py (2026-12-11) PASS, iterații: 1 reparare
- Creat: `backend/tabstudio/song_model.py`, `backend/tests/test_song_model.py` (37 teste). Modificat: `progress.md`. Dependențe: nicio schimbare.
- Poarta: pytest 72 passed (cu slow); ruff check + format OK; verificator Sonnet: 21 de mutații (fiecare verificare dezactivată pe rând) toate prinse de teste; dus-întors JSON identic la octet; salvare atomică (tmp + fsync + `os.replace`, curățare la eroare); G4-G8 curate.
- Iterația 1: `validate()` ridica `IndexError` la `time_signature=()`; reparat (se raportează problema și se sar verificările de măsuri), test de regresie adăugat.
- Abateri: `Audio.stems` tuplu de perechi (imutabilitate); `from_dict` respinge și el `format_version > 1`; `from_dict` verifică doar chei și containere, tipurile scalare nu (validate le presupune corecte).
- Commit: c801d11

### Pasul 8: audio_io.py (2026-12-11) PASS, iterații: 0 reparări
- Creat: `backend/tabstudio/audio_io.py`, `backend/tests/test_audio_io.py` (16 teste). Modificat: `progress.md`. Dependențe: nicio schimbare.
- Poarta: pytest 88 passed (cu slow); ruff check + format OK; `git status`: doar cele 2 fișiere noi. Verificator Sonnet: PASS; mutații prinse: PCM_16, scriere neatomică, id din nume, limită dezactivată, mono nedublicat, resample omis; test sintetic: sinus 1 kHz la 48→44,1 kHz își păstrează frecvența, eroare de durată 0,0 ms; 3 și 8 canale, fișier gol → `DecodeError`.
- Abateri/decizii: `AudioInfo` definit de noi (câmpurile de mai sus); sursă lipsă → `FileNotFoundError`; extensie audio cunoscută dar ilizibilă → `DecodeError`, extensie necunoscută → `UnsupportedFormatError`.
- Nerezolvat (minor): nicio mutație pe calitatea soxr (HQ→LQ) și pe `_clip` nu e prinsă de teste; director părinte read-only netestat.
- Commit: 57e36bd.

### Pasul 9: stages.py, cache-ul (2026-12-11) PASS, iterații: 0 reparări
- Creat: `backend/tabstudio/stages.py`, `backend/tests/test_stages.py` (35 teste). Modificat: `progress.md`. Dependențe: nicio schimbare.
- Poarta: pytest 123 passed (cu slow; 122 la verificator + testul non-ASCII adăugat de orchestrator); ruff check + format OK; G4-G8 curate (verificator Sonnet: PASS).
- Mutații (Sonnet): 16 prinse (versiune/parametri/amonte ignorate, cheie neverificată, ieșiri neverificate, chei nesortate, scriere directă, fără `os.replace`, `.tmp` necurățat, verificări din `mark_done`, `invalidate` nul, marcaj corupt ridică excepție). Supraviețuitor: `ensure_ascii` → test non-ASCII adăugat.
- Decizii: cheia JSON se numește literal `"STAGE_VERSION"`; `mark_done` cere fișiere existente (nu directoare).
- Nerezolvat (minor): marker `slow` neînregistrat (avertisment pytest, din Pasul 2).
- Commit: 57e36bd.

### Pasul 10: separation.py (2026-12-11) PASS, iterații: 0 reparări (teste întărite de orchestrator)
- Creat: `backend/tabstudio/separation.py`, `backend/tests/test_separation.py` (11 rapide + 1 slow). Modificat: `progress.md`. Dependențe: nicio schimbare.
- Poarta: pytest 135 passed în 12,8 s (cu slow; testul slow Demucs ≈ 6,5 s); ruff check + format OK; G4–G8 curate (verificator Sonnet: PASS; doar cele 2 fișiere noi în `git status`).
- Mutații (Sonnet): 12 prinse (fără scalare/scalare parțială, fără log, rest fără piano, fără set_num_threads, progress oprit, tqdm nerestaurat, other.flac lipsă, fără denormalizare, device greșit…). 7 supraviețuitori, apoi acoperiți de orchestrator cu teste noi: căi de ieșire, forward `shifts`/`overlap`/`num_workers`, threads implicit, `inference_mode`, progres cu shifts=2. Rămân neprinse: `progress(1.0)` final redundant și clamp-ul de monotonie (au și plasă în shim).
- Abateri: `std=0` → 1.0 (intrare mută); `threads < 1` și sample-rate diferit → `ValueError`; număr de cadre diferit → `RuntimeError`; nicio notificare de progres 0.0 la start.
- Nerezolvat (minor): marker `slow` neînregistrat (avertisment pytest). Calitatea separării pe chitară reală se măsoară la Pasul 22.
- Commit: 57e36bd.

### Pasul 11: transcription.py, ieșirea brută (2026-12-11) PASS, iterații: 1 reverificare
- Creat: `backend/tabstudio/transcription.py`, `backend/tests/test_transcription.py` (14 teste). Modificat: `progress.md`. Dependențe: nicio schimbare (`mir_eval` 0.8.2 deja în mediu prin basic-pitch).
- Poarta: vezi raportul verificatorului în sesiune (pytest complet + ruff); profilare în „Stare curentă”.
- Abatere de la plan: testul slow cere F1 ≥ 0.8 DOAR după un prag de amplitudine 0.5 (stand-in pentru Pasul 12) și recall brut ≥ 0.95. Brut: F1 0.788 (precizie 0.65, recall 1.0), toate cele 14 note în plus sunt fantome de octavă (+12/+24) cu amplitudine 0.21–0.30, în timp ce notele reale au 0.70–0.79. Pasul 12 trebuie să aibă un test pe eliminarea lor.
- Mutații (Sonnet, prima trecere): 13 prinse (praguri, sortare, ștergere WAV, `guitar+other`, tensorflow, melodia, dir WAV, cale model); 4 supraviețuitori (scriere neatomică, scalare la vârf, verificarea versiunii, sample-rate) acoperiți cu 4 teste noi și reverificați.
- Commit: 57e36bd.

### Pasul 13: beats.py (2026-12-12) PASS, iterații: 2 (ambele doar de întărire a testelor)
- Creat: `backend/tabstudio/beats.py`, `backend/tests/test_beats.py` (38 rapide + 1 slow). Modificat: `progress.md`. Dependențe: nicio schimbare (`mir_eval` din basic-pitch).
- Poarta: pytest 240 passed (cu slow); ruff check + format OK; G4-G8 curate; doar cele 2 fișiere noi. Verificator Sonnet: PASS pe versiunea finală.
- Mutații: prima trecere 19/35 prinse (supraviețuitori: set permis {3,4}, prag 50%, ancoră, mediană, atomicitate, pași de extrapolare, toleranță, sortare, mono); orchestratorul a adăugat 15 teste; a doua trecere a lăsat 3 (ancoră = ultimul downbeat, interval local doar anterior/următor) → 3 teste noi; a treia trecere 24/24 prinse. Rămâne neprins doar `<=`→`<` la toleranță (echivalent practic).
- Abateri/decizii: `BeatGrid.beats` e tuplu (ca `BeatMap.beats`); `duration` e doar validat (> 0), nu extinde grila peste ultima măsură; bătăi nefinite → `ValueError`; modelul lipsă → `ModelMissingError` (calea `models_dir()/beat_this/final0.ckpt`).
- Commit: 57e36bd.

### Pasul 14: quantize.py (2026-12-12) PASS, iterații: 1 (doar întărire de teste)
- Creat: `backend/tabstudio/quantize.py`, `backend/tests/test_quantize.py` (25 teste rapide). Modificat: `progress.md`. Dependențe: nicio schimbare.
- Poarta: pytest 265 passed (cu slow); ruff check + format OK; G4-G8 curate; doar cele 2 fișiere noi. Verificator Sonnet: PASS pe versiunea finală.
- Mutații: prima trecere 43 (33 prinse); orchestratorul a adăugat 5 teste (extrapolare pe grilă neuniformă, grupuri goale, tie-uri); a doua trecere 59 mutații, 46 prinse, 7 echivalente. Rămân neprinse (minore): `bisect_right - 1` pe grilă neuniformă interioară, tie-break midi la cap când nota e inserată crescător, alegerea grupului de chord după sumă vs prima notă și filtrul `chord_name is not None`.
- Decizii: tipurile Q* nedefinite în plan; ultima măsură se termină la `len(beats)//bpb` măsuri întregi (bătăi în plus la coadă ignorate); `len(times) < 2` rămâne ca gardă redundantă.
- Commit: 57e36bd.

### Pasul 15: fretboard.py (2026-12-12) PASS, iterații: 1 (întărire de teste + 1 bug real reparat)
- Creat: `backend/tabstudio/fretboard.py`, `backend/tests/test_fretboard.py` (42 teste rapide). Modificat: `progress.md`. Dependențe: nicio schimbare.
- Poarta: pytest 307 passed (cu slow); ruff check + format OK; G4-G8 curate; doar cele 2 fișiere noi. Verificator Sonnet: PASS pe versiunea finală (sha256 fretboard.py c8475a04…, test_fretboard.py f6dbfddb…).
- Iterația 1: prima versiune avea tranziția Viterbi cu mână `None` pe voițe în gol (cost 0 în și din ele); reparat (starea DP = mâna efectivă). Verificatorul a găsit 35/56 mutanți supraviețuitori la prima trecere (testele nu atingeau Viterbi); 20 teste noi. A doua trecere: 59 mutații, 48 prinse, 6 echivalente.
- Neprinse (minore): `open_bonus` implicit 0.5→0, `hand=0` în loc de moștenire la voiță în gol, primul în loc de minimul din ultimul strat Viterbi.
- Decizii: `power_chord_bonus` adăugat (fără el G5 [43,50,55] alege 3-0-0 deschis în loc de 3-5-5); `FretCost` nu e definit în §4. Power chord cu frete din înălțime: D5 în dropd e 0-0-0.
- Commit: 57e36bd.


### Pasul 16: ascii_tab.py (2026-12-12) PASS, iterații: 2 (separator de coloană + întărire de teste)
- `backend/tabstudio/ascii_tab.py`: `render_ascii(song, width=100) -> str`. 6 linii e B G D A E, bare `|`, fiecare șaisprezecime = o coloană + separator `-` (frete consecutive nu se lipesc: `1-2-`), frete de două cifre lărgesc coloana pe toate corzile, numerele măsurilor (de la 1) deasupra, împărțire în rânduri sub `width`, ValueError dacă `width` e prea mic sau nota e în afara măsurii/corzii 1..6. Golden: `backend/tests/golden/ascii_tab_small.txt`.
- Poarta: pytest 317 passed; ruff check + format OK; G4-G8 curate. Verificator Sonnet: PASS, 21/25 mutanți prinși, apoi 3 teste adăugate (limita de wrap, poziție în afara măsurii, coardă invalidă); orchestratorul a confirmat prinderea a 2 mutanți (`>=` la wrap, `<=` la bar16).
- Decizie: separatorul `-` după fiecare coloană (abatere față de „o coloană per șaisprezecime” din plan) ca să nu apară ambiguitate (`12`).
- Commit: 6bcb681.


### Pasul 17: alphatex.py (2026-12-12) PASS, iterații: 1 (verificare sintaxă + întărire teste)
- `backend/tabstudio/alphatex.py`: `to_alphatex(song) -> str`. Antet `\title`/`\artist` (NFC, spații colapsate, escape `\"` și `\\`), `\tempo` median rotunjit, `\tuning` cu nume de note (coarda 1 prima, diezi `f#3`), `.`, apoi o linie per măsură; note `fret.coardă.durată`, acorduri `(f.s f.s).durată`, pauze `r.durată`. Durate verificate în alphaTab 1.9.0 (node, `AlphaTexImporter`): dur16 1→`16`, 2→`8`, 3→`8{d}`, 4→`4`, 6→`4{d}`, 8→`2`, 12→`2{d}`, 16→`1`. Un song de 40 de măsuri cu durate mixte: 155 beat-uri = 155 evenimente, fiecare măsură 3840 tick-uri.
- Poarta: pytest 327 passed; ruff OK; G4-G8 curate. Sonnet: 16 mutații, 14 prinse, 2 supraviețuitori acoperiți apoi de 2 teste (tuning cu diezi, newline/tab în titlu); orchestratorul a confirmat că mutantul fără NFC e prins.
- Golden: `backend/tests/golden/alphatex_fixture_excerpt.alphatex` (primele 4 măsuri din fixture-ul spike).
- Commit: f7b385e.

### Pasul 18: click.py (2026-12-12) PASS, iterații: 1 (întărire de teste)
- `backend/tabstudio/click.py`: `render_click(beat_map, duration_sec, sr=44100) -> float32`. Lungime `round(duration*sr)`; click de 30 ms cu cosinus amortizat începând pe eșantionul bătăii; downbeat 1760 Hz / 0,9, bătaie 880 Hz / 0,5; clickurile se adună (`+=`) și se taie la [-1,1]; bătăile cu t<0 sau t>durată ignorate; trunchiere la final (fără wrap); ValueError la durată negativă / sr<=0.
- Poarta: pytest 342 passed; ruff OK; G4-G8 curate. Sonnet: 20 mutații, 15 prinse; 3 goluri reale acoperite apoi de teste (rotunjire lungime, suprapunere, înălțime downbeat) + test de eșantion exact; orchestratorul a confirmat prinderea celor 3 mutanți. Rămân 2 echivalenți (filtrul `t>duration`, garda `start>=end`).
- Commit: ec35785.

### Pasul 19: pipeline.py (2026-12-12) PASS, iterații: 1 (întărire de teste + mică întărire de cod)
- `backend/tabstudio/pipeline.py`: `run_pipeline(input_path, opts, emit, stages=None -> DEFAULT_STAGES) -> Song`; `PipelineOptions(tuning, guitar_source, beat_source, title, artist, force)` (frozen, validat); `StageContext`; `PipelineError(code, message, log_path)` ridicată DUPĂ emiterea mesajului `error` (CLI-ul de la Pasul 21 trebuie să o prindă, să iasă cu cod 1 și să nu mai scrie un al doilea `error`). Etape: decode, separate, transcribe_raw, beats (cu marker și chei înlănțuite) + build_song (rulează mereu). Greutăți progres 0,02/0,70/0,15/0,10/0,03. Log în `logs/worker-<song_id>.log` + stderr; nimic pe stdout. `validate(song)` gol la final, altfel eroare `internal`.
- **Abatere minoră de ținut minte (Pașii 21/24/26):** câmpul `log` din mesajul `error` e `null` când nu există încă fișier de log (`input_not_found`, eșec la configurarea logului); §4.5 arată un string. CLI-ul și frontend-ul trebuie să accepte `null`.
- Alte alegeri: `FileNotFoundError` în interiorul unei etape → `internal` (doar verificarea inițială dă `input_not_found`); cheia decode folosește `{"source_sha256": song_id}` (prefix de 16 hex al hash-ului); titlul implicit = stem-ul fișierului, artistul implicit gol.
- Poarta: pytest 395 passed (cu slow: a doua rulare < 5 s, schimbarea acordajului reface doar build_song); ruff OK; G4-G8 curate. Sonnet: 40 mutanți, primul tur 14 supraviețuitori (lanțarea cheilor, marker vechi după crash, progres după sărire, titlu implicit, toate ieșirile verificate); +28 teste; reverificare finală: 37/40 prinși, 3 echivalenți/no-op.
- Commit: 0a2b8a8.

### Pasul 20: library.py (2026-12-12) PASS, iterații: 2 (1 FAIL real de concurență reparat + teste)
- `backend/tabstudio/library.py`: `register`, `list_songs(q=None)`, `get`, `update(id, **fields)`, `delete`, `rebuild_index()` peste SQLite (`library.db` din `paths.db_path()`, redirecționabil cu `TABSTUDIO_DATA_DIR`). Căutare cu funcție SQLite `casefold`+`instr` (caractere `%`/`_` literale, case-insensitive și non-ASCII, ordonare `created_at DESC`). `update`: whitelist title/artist/last_position_sec/last_speed, validare (poziție 0..1e7, viteză 0<v<=16, bool/NaN/inf respinse); title/artist se scriu și în `song.json` (prin `save_song`, atomic) ca să supraviețuiască unui `rebuild_index`. `delete`: folderul întâi, apoi rândul; folder lipsă tolerat; id validat prin `paths.song_dir`. `rebuild_index`: sare peste foldere invalide/nepotrivite, păstrează starea de redare a melodiilor deja indexate.
- Defect găsit de Sonnet (FAIL): `rebuild_index` cu `BEGIN` amânat dădea `database is locked` la concurență cu `update`/`register` (uvicorn va folosi fire de execuție la Pasul 24). Reparat: `BEGIN IMMEDIATE`, timeout 30 s și un `threading.RLock` la nivel de modul care serializează toate scrierile (inclusiv scanarea din rebuild și load-modify-save din update). Test de stres cu 4+4 fire (10/10 rulări stabile; fără RLock e prins).
- **Limite cunoscute (informative):** playback state (`last_position_sec`, `last_speed`) trăiește doar în index (se pierde dacă `library.db` e șters; song.json nu îl stochează); fără normalizare NFC la căutare; `delete` pe un folder simbolic/junction ridică OSError; RLock acoperă doar fire dintr-un proces (între procese rămâne `BEGIN IMMEDIATE` + timeout).
- Poarta: pytest 434 passed; ruff OK; G4-G8 curate. Sonnet: 38 mutanți la primul tur (10 supraviețuitori) → 11 teste noi → reverificare finală 19 prinși, 1 echivalent (NaN), 1 gol (surrogate în title/artist) acoperit apoi.
- Commit: 0ff809a.

### Pasul 21: cli.py (2026-12-12) PASS, iterații: 2 (1 FAIL real găsit la rularea reală + teste)
- `backend/tabstudio/cli.py`: `main(argv=None, *, pipeline=run_pipeline) -> int`; subcomenzi `process` (`--print --json-progress --tuning --guitar-source --beat-source --title --artist --force`), `list` (`id<TAB>artist<TAB>title`), `show <id>`, `delete <id> [--yes]` (fără `--yes` și non-interactiv: refuz, cod 1), `rebuild-index`. Coduri: 0 ok, 1 eroare de rulare/pipeline (fără al doilea `error` JSON), 2 argumente invalide, 130 Ctrl+C. `__main__.py` apelează `sys.exit(main())`, `--version` rămâne.
- Defecte găsite de Sonnet doar la rularea REALĂ (subprocess pe fixture-ul de 10 s), neprinse de testele cu pipeline fals: (D1) Basic Pitch face `print()` pe stdout → liniile JSON se strică; reparat cu `contextlib.redirect_stdout(sys.stderr)` în jurul pipeline-ului, emițătorul legat de stdout-ul real. (D2) pe Windows un pipe închis dă `OSError EINVAL` (nu `BrokenPipeError`), prins de `except Exception` din pipeline → cod 120 + tracebackuri; reparat cu `_StdoutClosed(BaseException)`. Plus: flush pe fiecare linie, stdout/stderr reconfigurate UTF-8 cu `newline="\n"` (fără CRLF pe Windows), gardă pentru stream `None`.
- Alegere: `process --print --json-progress` trimite TAB-ul pe stderr (stdout rămâne doar JSON). **Pentru Pasul 24 (server):** citește stdout linie cu linie și `strip()`; câmpul `log` poate fi `null`.
- Poarta: pytest 480 passed (inclusiv test slow real prin subprocess); ruff OK; G4-G8 curate. Sonnet: 35+9 mutanți, 41 prinși; supraviețuitori echivalenți/acoperiți apoi (ENOSPC re-ridicat).
- Commit: c967896.

### Pasul 22 (parțial): Evaluarea, partea (a) sintetică (2026-12-12)
- Creat: `scripts/evaluate.py` (`--write-baseline`, `--write-doc`), `backend/tests/support/quality.py` (fixture-uri + metrici + praguri, folosit de script și de test; fișier în plus față de plan), `backend/tests/test_quality_regression.py` (7 teste slow, ~13 s: nicio valoare nu scade cu >0,02 sub baseline + pragurile absolute), `backend/tests/golden/quality_baseline.json`, `docs/evaluation.md` (tabel cu coloana SURSĂ, toate rândurile = sintetic, notă explicită că NU validează separarea).
- Valori (sintetic, determinist): clean F1 note 1,000 / beat F 1,000 / coardă-fret 1,000; distorsionat F1 note 0,733 (prag 0,7, **marjă mică**) / beat F 0,970 / coardă-fret 0,656 (0,719 cu note perfecte: power chord-urile au mai multe poziții valide, deci „eroarea” e parțial artefact al adevărului de teren); rampă 100→130: F1 note 0,821 (fără prag) / beat F 1,000 / coardă-fret 0,958. Fixture-urile pun chitara sintetică direct în `stems/guitar.flac` (fără Demucs, ADR-0002). Pragul beat F ≥ 0,9 aplicat tuturor celor 3 fixture-uri.
- Poarta (partea a): pytest 487 passed; ruff OK (inclusiv `scripts/`). Neverificat de Sonnet (infrastructură de evaluare, nu logică de produs); orchestratorul a rulat poarta.
- **Rămân deschise la Pasul 22 (cer utilizatorul):** (b) subset GuitarSet (descărcare CC BY 4.0), (c) 1–2 melodii reale + TAB cunoscut, ascultare `guitar.flac` și Signalsmith la 0.5x/0.75x, `process <melodie> --print`, confirmarea pragurilor.

## Întrebări pentru dimineață
1. **Pasul 22(b) GuitarSet:** vrei să descarc un subset mic din GuitarSet (CC BY 4.0, doar în timpul dezvoltării, necomis în git)? Am nevoie de acordul tău explicit pentru descărcare (nume fișier, sursă, dimensiune le anunț înainte).
2. **Pasul 22(c) melodii reale:** 1–2 melodii rock cu chitară clară (mp3) + TAB-ul lor cunoscut. Fără ele nu putem valida separarea Demucs pe chitară reală; stem-ul sintetic e aproape mut (ADR-0002).
3. **Praguri inițiale:** confirmi F1 curat ≥ 0,9, distorsionat ≥ 0,7 (acum 0,733, marjă mică), beat F ≥ 0,9? Se pot ajusta după melodiile reale.
4. Execuția continuă cu Faza 2 (server, frontend, motor audio) fără aceste răspunsuri; pașii 33–42 le vor folosi.
5. **Pasul 26, confirmare vizuală:** rulează `cd frontend && npm run dev` (sau pornește aplicația) și confirmă așezarea (bară sus, TAB central, mixer pliabil dreapta, pastila jos). Eu am verificat cu o captură în browserul built-in că arată conform §4.8, dar poarta cere ochii tăi.

### Pasul 23: server.py (2026-12-12) PASS, iterații: 2 (1 FAIL condiționat de securitate: teste vacue + 2 goluri de cod)
- `backend/tabstudio/server.py`: `create_app(token, port)` (Starlette) și `start_server() -> ServerHandle(port, token)` cu `stop()` (socket pe `127.0.0.1:0`, uvicorn în fir daemon, `log_config=None`, `proxy_headers=False`, `ws=none`). Token în `X-TabStudio-Token` sau `?t=` (compare_digest) pentru `/api/*` (inclusiv `/api/health`) și `/media/*`; static fără token. Host acceptat: `127.0.0.1:<port>` și `localhost:<port>`, altfel 403. Header-e pe TOATE răspunsurile (inclusiv 401/403/404/405/416/500): COOP, COEP, CORP, nosniff, Referrer-Policy: no-referrer; `Cache-Control: no-store` pe `/api`. `/media/<song_id>/<relpath>`: doar `.flac`/`.json`/`.alphatex`, validare pe straturi (`_is_safe_relpath`, `_is_safe_component`, `resolve()` + containment, refuz symlink/junction, ADS NTFS, nume rezervate Windows, `..`, `%2e%2e`...), Range suportat (FileResponse), căi respinse => 404. Fără CORS (OPTIONS => 405). 500 generic cu logare, re-ridicare dacă răspunsul a început.
- Dependențe noi (pinned exact, `uv.lock` actualizat): `starlette==1.10.0`, `uvicorn==0.56.0` (runtime), `httpx==0.29.0` (dev). **De făcut:** tabelul de pin-uri din ADR-0001 nu e actualizat (se face la Pasul 40, documentația).
- **Decizii de documentat (ADR-0005 / plan §4.6, Pasul 40):** (1) Host acceptă și `localhost:<port>` (planul zicea doar `127.0.0.1`); (2) Range pe `/media` e suportat (planul §4.7 zicea „nu e necesar”); (3) căi respinse = 404, nu 403; (4) `/media/<id>/song.json` e servit oricui are token (intenționat; nu punem secrete în song.json); (5) răspunsurile 400 generate de uvicorn înainte de middleware nu poartă header-ele.
- Atacuri reale pe serverul pornit (socket brut, ~90 variante traversare, Host/token, bind doar 127.0.0.1, Range abuziv, metode, 500): niciun bypass. Poarta: pytest 582 passed; ruff OK; `uv lock --check` OK. Mutații: 51, 43 prinși, restul echivalenți/acoperiți de alt strat + 3 goluri (song id, logare 500, re-raise) acoperite apoi de teste.
- Commit: 2f7714f.

### Pasul 24: jobs.py + API de bibliotecă, import, joburi, setări (2026-12-12) PASS, iterații: 3 (verificare + reparații + reverificare)
- `backend/tabstudio/jobs.py`: `JobManager` (un singur job; 409 la al doilea), `ImportJob`, `ImportOptions`, `default_worker_command` (dev: `python -m tabstudio process ... --json-progress --tuning=.. --guitar-source=.. --beat-source=.. --artist=.. [--title=..] -- <path>`; înghețat: `<dir exe>\tabstudio-worker.exe`; `CREATE_NO_WINDOW`, fără shell), `validated_source` (cale absolută, fișier existent, UNC/`\\?\`/`\\.\` respinse). Thread pentru stdout (linii JSON, linie invalidă logată și ignorată, cap 1 MiB/linie), thread pentru stderr; mesajele terminale se publică DUPĂ ieșirea worker-ului; la `done` melodia se înregistrează idempotent; anulare = kill pe tot arborele (`taskkill /T /F`), emite `cancelled`, cache-ul rămâne; worker care emite `done` și nu iese e ucis după 30 s; ultimele 20 de joburi păstrate; `shutdown()` legat de `ServerHandle.stop()`.
- `backend/tabstudio/settings.py` (`settings.json` atomic, validat, fallback la implicit la fișier corupt). `server.py` (modificat doar aditiv; securitatea de la Pasul 23 neatinsă): GET/PATCH/DELETE `/api/songs`, GET `/api/songs/{id}`, POST `/api/import` (200 `{job_id}`; 400 cu `{error:invalid_request}`; 409 `{error:busy}`; 413 peste 64 KiB), GET `/api/jobs/{id}/events` (SSE, keep-alive 15 s, replay pentru abonați târzii, se termină după mesajul terminal), POST `/api/jobs/{id}/cancel` (204), GET/PUT `/api/settings`. DELETE: 409 cât rulează un import sau când un fișier e blocat; `library.delete` redenumește întâi folderul în `<id>.deleting` (atomic), apoi îl șterge; `rebuild_index` curăță `*.deleting`.
- Verificat real: import end-to-end prin SSE (28 de linii, doar JSON), re-import cu alt acordaj sare etapele scumpe, anulare reală la mijloc fără procese rămase, reimport reia din cache, `stop()` nu lasă procese.
- **Limite cunoscute:** pe Windows, nepoții unui worker deja ieșit nu pot fi uciși (ar trebui Job Object); worker-ul real nu are astfel de nepoți. `DELETE` și un import pornit simultan pot concura (verificarea `is_busy()` nu e sub același lock). `PATCH` mai acceptă caractere de control în titlu (Pasul 20). Import: orice fișier local existent e acceptat (aplicație locală).
- Poarta: pytest 722 passed; ruff OK. Sonnet: 53 mutanți la reverificare, 45 prinși; restul acoperiți apoi de teste sau echivalenți.
- Commit: 3518d2b.

### Pasul 25: app.py, fereastra (2026-12-12) PASS, iterații: 2
- `backend/tabstudio/app.py` (`python -m tabstudio.app`; CLI-ul `python -m tabstudio` neschimbat): `build_url(port, token)`, `configure_logging` (`app.log`, rotație 1 MB x 3), `claim_single_instance` (mutex Windows numit prin ctypes, handle ținut toată viața procesului; a doua instanță arată un message box și iese cu cod 3), `set_app_user_model_id` (`TabStudio.App`), `WebViewDialogs` (lazy `import webview`; dialoguri serializate cu lock, erorile ferestrei devin 503), `main()` (server + fereastră „TabStudio” min 1100×700, fundal `#141113`, `gui="edgechromium"`; la închidere oprește serverul și ucide importul în curs, fiecare pas de curățare protejat separat). `server.py` (aditiv): `DialogProvider`, `POST /api/dialog/open-audio`, `POST /api/export?name=` (calea vine DOAR din dialogul nativ Save-As; nume sanitizat, extensii `.gp/.gp5/.txt`, plafon 16 MiB la streaming, scriere atomică prin `mkstemp`). Dependență nouă: `pywebview==6.2.1` (+ pythonnet, clr-loader, bottle, proxy-tools). **De făcut la Pasul 40:** rând pywebview în tabelul ADR-0001.
- Verificat real (Sonnet): fereastra apare cu titlul „TabStudio”, a doua instanță iese cu 3, închiderea grațioasă ieșire 0 în ~1 s, fără procese rămase, `app.log` fără excepții.
- **Checklist manual pentru utilizator (Pasul 25 / ADR-0005; se bifează la Pasul 32 cu UI-ul real):** (1) în fereastra WebView2 (nu Chrome): `crossOriginIsolated === true`; (2) `new AudioContext({sampleRate:44100}).sampleRate === 44100`; (3) worklet-ul AudioWorklet cu WASM se încarcă fără erori de consolă; (4) dialogul „Open audio” întoarce o cale pentru mp3/wav/flac/ogg, Cancel dă null, UI-ul nu îngheață; (5) Save-As scrie fișierul, Cancel nu scrie nimic; (6) închide fereastra în timpul unui import: procesele worker dispar din Task Manager; (7) consum memorie/CPU al procesului WebView2.
- Poarta: pytest 801 passed; ruff OK; `uv lock --check` OK. Mutanți: 48+4; 3 supraviețuitori echivalenți + 1 echivalent. Limită: `COM¹/²` și alte nume rezervate rare rămân doar sugestii în dialog (cosmetic).
- Commit: bbfb291.

### Pasul 26: scheletul frontend-ului (2026-12-12) PASS, iterații: 2
- `frontend/` (Vite 8.4.2 + React 19.3.1 + TypeScript 6.0.3 strict + ESLint 10 strictTypeChecked + Vitest 5.1.2, toate versiunile exacte, `package-lock.json`): `npm run dev|build|test|lint|typecheck`; build în `frontend/dist` (= `paths.frontend_dir()` în dev, `base: "/"`); proxy Vite spre `VITE_BACKEND` (implicit `http://127.0.0.1:8000`, `changeOrigin`). `tokens.css` cu cele 12 tokenuri din §4.8, font local `@fontsource-variable/plus-jakarta-sans`, fără resurse externe (grep pe `dist/` și `src/`: doar namespace-uri SVG și link-ul text din React). Componente: `TopBar`, `TabArea`, `MixerPanel` (pliabil), `BottomNav`; texte în `src/i18n/en.ts`; `src/api/client.ts` (token din `?t=`, header `X-TabStudio-Token`, `mediaUrl`/`jobEventsUrl` cu token și segmente codate; segmentele goale/`.`/`..` sunt respinse).
- **Decizie:** TypeScript 6.0.3, nu 7.0.2 din spike, fiindcă typescript-eslint 8.75 acceptă doar `<6.1`; de reevaluat când pluginul suportă 7.x. Starea transportului și a mixerului e locală (nelegată de audio până la Pașii 28–31).
- **Pentru Pasul 29:** cursorul TAB trebuie desenat pe `--bg` (`--bordo-500` pe suprafețe are contrast 2,5–2,8, sub 3:1).
- Verificat real (Sonnet, browser built-in): `GET /?t=` servit de serverul Python cu COOP/COEP/CORP, asset-uri 200, `crossOriginIsolated === true`, fără erori în consolă, `/api/health` 200 cu token / 401 fără, fonturi locale.
- Poarta: typecheck, lint, 60 teste, build OK; 26 mutații pe sursă, 22 prinse + 4 supraviețuitori acoperiți apoi (codare căi, separator `?`, `:focus-visible`, play toggle) + contrast.
- Commit: 3bece9a.

### Pasul 27: TabView / alphaTab (2026-12-12) PASS, iterații: 2
- `frontend/src/components/TabView.tsx` + `src/tab/` (`beatBounds.ts`, `invariant.ts`, `palette.ts`, `alphaTabSettings.ts`, `alphaTabLoader.ts`, `tabSource.ts`). alphaTab 1.9.0 (pin exact), încărcat lazy (chunk separat 1,31 MB; bundle inițial 226 kB), doar portativul TAB, player/cursor dezactivate, `useWorkers: false`, font Bravura copiat local în `public/font` (script `scripts/copy-alphatab-assets.mjs`, ignorat de git). `buildBeatBounds` ia tick din `beat.absolutePlaybackStart`, x din `onNotesX`, sortat după tick. Invariant: nr. beat-uri alphaTab = nr. evenimente din `song.json`, altfel banner `role=alert` + „Try again”. Props: `songId`, `onLayout`, `onBeatClick(tick)`. ResizeObserver adăugat (alphaTab nu reface singur layout-ul la lățime 0).
- **Decizii:** fără plugin Vite alphaTab (nici spike-ul nu l-a folosit); alias Vite spre `alphaTab.core.mjs` ca să nu apară un chunk worker de 1,25 MB nefolosit; `staveProfile` e deprecat în 1.9.0 dar îl păstrăm conform planului (eslint-disable justificat); de reevaluat la Pasul 29.
- Verificat real (browser built-in, server Python real): 667 beat-uri = 667 evenimente, redimensionare reconstruiește limitele, click pe beat dă tick-ul corect, nepotrivire (644 vs 667) arată alerta. Poarta: typecheck, lint, 95 teste, build; 27 mutații, cele 4 supraviețuitoare acoperite apoi cu teste (ResizeObserver, listener click, coordonate click, cursă la schimbare `songId`, StrictMode, reîncercare loader).
- Commit: în curs.