# TabStudio — plan.md

> Documentul de referință al proiectului. Orchestratorul îl citește la începutul fiecărei sesiuni, împreună cu `progress.md`, și **nu scanează restul codului**.
> Planul se schimbă doar cu acordul utilizatorului. Progresul nu se scrie aici, ci în `progress.md`.

---

## Execuția pe faze (decis 2026-12-12, la cererea utilizatorului)

Cei 42 de pași rămân specificația (§5). Din 2026-12-12 **execuția se face pe faze**, nu pe micro-pași: un constructor Haiku primește o fază întreagă (pașii care ating același modul), orchestratorul verifică faza (diff + poarta G1–G8 prin comenzi reale) și se oprește pentru acordul utilizatorului înainte de faza următoare. Pașii marcați „Sonnet” în §5 (investigativi) pot fi preluați de orchestrator în cadrul fazei.

**Starea la 2026-12-14:** toți pașii 1–53 sunt implementați și testați local; rămân doar verificările manuale ale utilizatorului (Pasul 22c: melodii reale, Pasul 32: checklist WebView2, Pasul 39: Sandbox offline, Pasul 42: release). Numerele GuitarSet (30 de fragmente, acustică reală) trăiesc în `docs/evaluation.md`; testele de regresie sunt verzi pe `backend/tests/golden/quality_baseline.json`. Istoricul complet e în `progress.md`.

| Faza | Pași | Module / fișiere | Punct de verificare (pe lângă G1–G8) | Cine |
|---|---|---|---|---|
| **A. Player** | 28 (finalizare), 29, 30, 31 | `frontend/src/audio/`, `src/sync/`, `src/mixer/`, `src/player/`, `TopBar`, `MixerPanel`, `TabArea`, `App` | typecheck, lint, vitest, build; bancul offline `bench.html` (eroare medie < 1 ms, bypass exact la 1x); redare reală în browser pe serverul Python (cursor, seek prin click, viteze, M/S) | Haiku + orchestrator |
| **B. Validare cu utilizatorul** | 32, 22 (b)/(c) | doar `progress.md`, `docs/evaluation.md`, eventual praguri în `backend/tests/support/quality.py` | checklist-ul Pasului 32 semnat de utilizator în WebView2 (3 viteze, seek, M/S, 5 min fără derivă, CPU/memorie); melodii reale + GuitarSet (cer acordul la descărcare) | utilizatorul + orchestrator |
| **C. Fluxuri de utilizare** | 33, 34, 35, 36 | `frontend/src/components/` (modale Import, Melodiile mele, Setări, Ajutor), `src/api/client.ts`; backend doar aditiv (ex. endpoint de diagnostic în `server.py`) | vitest pe reduceri/formatări; import real end-to-end prin SSE în browser; export `.gp` deschis din nou în alphaTab | Haiku |
| **D. Împachetare** | 37, 38 | `packaging/tabstudio.spec`, `packaging/installer.iss`, `scripts/build.ps1` | `dist` rulează local cap-coadă; installer construit, dimensiune notată | orchestrator / Sonnet |
| **E. Lansare** | 39, 40, 41, 42 | `docs/`, `README.md`, `THIRD_PARTY_NOTICES.md`, `docs/release-checklist.md` | Sandbox offline + PC-ul prietenului (utilizatorul); docs EN aprobate înainte de RO; tag și release doar cu acordul utilizatorului | Haiku (texte) + utilizatorul |
| **F. Calitatea TAB-ului** (din 2026-12-14, prioritatea 1) | 43, 44, 45, 46 | `scripts/evaluate_guitarset.py`, `tests/support/guitarset.py`, `beats.py`, `pipeline.py`, `cleanup.py`, `transcription.py`, `guitar_presence.py`, `fretboard.py`, `docs/evaluation.md` | cifrele din poarta fiecărui pas (reglaj pe train, raportare pe holdout) față de baseline-ul din `docs/evaluation.md`; un prag care nu e atins se raportează, nu se coboară | Haiku + orchestrator |
| **G. Fluxuri de utilizare** (47–50) | 47, 48, 49, 50 | `frontend/src/components/`, `src/player/`, `src/sync/autoScroll.ts`, `src/tab/` (scroll), `src/api/client.ts`, `src/i18n/en.ts`; backend aditiv (`server.py`, `jobs.py`) | vitest; import real prin SSE în browser; restaurarea poziției și a vitezei la redeschidere; Reprocess din cache; auto-scroll și scurtături | Haiku |
| **H. Fiabilitate** (51–53) | 51, 52, 53 | `jobs.py`, `server.py`, `library.py`, `pyproject.toml`, `pytest.ini`/config pytest | teste reale: procese rămase după anulare (Windows), header-e pe răspunsurile 400, `pytest` din rădăcină fără avertismente | Haiku + orchestrator |
| **I. Documentație** (54) | 54 | `plan.md` §4, `progress.md` | §4 reflectă codul real; nimic din „Probleme cunoscute” care nu mai e adevărat | Haiku (texte) + orchestrator |

Paralelism: B poate rula în paralel cu C (fișiere independente). D depinde de C (frontend-ul final intră în `dist`), E depinde de D. F, G, H și I se fac **după** Faza E, în ordinea F → G → H → I, cu maximum 2 constructori în paralel. F depinde de evaluarea din Pasul 22 (b).

---

## 0. Protocolul de lucru (de citit primul)

### 0.1 Roluri

| Rol | Cine | Ce face | Ce NU face |
|---|---|---|---|
| Utilizatorul | tu | Aprobă fiecare pas, orice schimbare de plan sau contract și fiecare commit. | — |
| Orchestrator | sesiunea principală | Citește `plan.md` + `progress.md`, rulează verificarea de pornire, împarte pasul în sarcini, trimite la verificare, actualizează `progress.md`, explică utilizatorului, propune commit-ul, se oprește. | Nu scrie el codul pașilor marcați „Haiku”. Nu trece singur la pasul următor. |
| Constructor | Haiku 5.5 (sub-agent) | Scrie codul și testele unei sarcini. | Nu citește alte fișiere decât cele primite. Nu adaugă dependențe nelistate. Nu modifică contracte. |
| Verificator | Sonnet 5.5 (sub-agent) | **Rulează** comenzile din poartă, citește diff-ul pasului, dă verdict `PASS` sau `FAIL` cu lista numerotată a problemelor. | Nu repară el problemele. Nu dă `PASS` pe baza afirmațiilor constructorului. |

Pașii marcați **Executant: Sonnet** (dependențe, spike-uri, motorul audio, împachetarea) sunt investigativi. Nu se dau la Haiku: îi execută un sub-agent Sonnet sau orchestratorul.

### 0.2 Ciclul unei sesiuni

1. Citește `plan.md` și `progress.md`. Nimic altceva.
2. **Verificarea de pornire** (ieftină, obligatorie):
   - `uv run --project backend pytest -q -m "not slow"`
   - `npm test --prefix frontend`, după ce există frontend.

   Dacă ceva e roșu, starea din `progress.md` nu mai corespunde realității. Te oprești, îi raportezi utilizatorului și repari înainte de orice pas nou.
3. Ia pasul curent din `progress.md` și citește **doar** fișierele din câmpul „Context de citit” al pasului.
4. Împarte pasul în 1–3 sarcini pentru Haiku. O sarcină înseamnă un fișier sursă și testele lui. Fiecare constructor primește: secțiunea pasului, contractele din §4 la care trimite pasul și fișierele din „Context de citit”.
5. Verificatorul Sonnet aplică poarta (§0.3).
   - `FAIL`: lista de probleme se întoarce la constructor.
   - **Maximum 3 iterații.** După a treia, orchestratorul se oprește și îi raportează utilizatorului. De regulă înseamnă că pasul trebuie spart în bucăți mai mici sau că specificația e greșită.
6. `PASS`: orchestratorul actualizează `progress.md` (§0.4), îi explică utilizatorului ce s-a construit și conceptele noi, apoi propune commit-ul.
7. **Stop.** Pasul următor începe doar cu acordul utilizatorului, ideal într-o sesiune nouă.

### 0.3 Poarta de calitate (Definition of Done), la FIECARE pas

Un pas e gata doar când toate condițiile de mai jos sunt adevărate, **verificate prin comenzi rulate**:

- **G1.** Toate testele trec, inclusiv cele ale pașilor anteriori, și cele marcate `slow`: `uv run --project backend pytest -q`. Pentru frontend: `npm test --prefix frontend`.
- **G2.** Lint și formatare curate:
  - backend: `uv run --project backend ruff check .` și `ruff format --check .`;
  - frontend: `npm run lint` și `npm run typecheck`.
- **G3.** Criteriile de acceptare ale pasului sunt îndeplinite: comenzile lor au fost rulate și ieșirea a fost citită.
- **G4.** Nu există `TODO`, `pass` de umplutură, teste `skip`/`xfail` nejustificate, cod comentat, fișiere nefolosite sau print-uri de debug.
- **G5.** Semnăturile publice și formatele respectă contractele din §4. Orice abatere înseamnă **oprire și întrebare către utilizator**. Contractul nu se „adaptează” în tăcere.
- **G6.** Nimic nu accesează internetul la rulare. Nicio cale nu e fixată pe calculatorul de dezvoltare: totul trece prin `paths.py`.
- **G7.** Funcțiile publice au type hints și un docstring scurt în engleză.
- **G8.** S-au creat sau modificat doar fișierele listate la pas. Orice alt fișier se justifică în jurnalul din `progress.md`.

**Ce înseamnă „perfect”:**
- La pașii obișnuiți: G1–G8 integral.
- La **spike-uri**: G4 și G7 se relaxează (e cod de explorare, stă în `spikes/`), dar G3 rămâne. Spike-ul e gata când a răspuns la întrebarea lui și răspunsul e scris într-un ADR.
- La pașii cu **calitate muzicală** (AI): pragurile măsurate din criteriile pasului, nu perfecțiune absolută.

### 0.4 Actualizarea progress.md

- **„Stare curentă”** se **rescrie** la fiecare pas: pasul curent, ce funcționează, comenzile utile, dependențele cu versiuni, problemele cunoscute, deciziile deschise.
- **„Jurnal”** primește o intrare scurtă per pas (≤ 10 rânduri): fișiere create/modificate, dependențe adăugate, rezultatul porții, decizii, hash-ul commit-ului.
- Deciziile cu impact lung devin fișiere `docs/adr/NNNN-titlu.md`. În `progress.md` apare doar link-ul.
- `progress.md` rămâne sub ~300 de rânduri. Intrările vechi din jurnal se comprimă.

### 0.5 Reguli generale

- Niciun commit fără acordul utilizatorului. Recomandat: **un commit per pas trecut**, ca punct sigur de revenire. Hash-ul intră în jurnal.
- Dependențele se adaugă doar prin `uv add` sau `npm install`, ca lockfile-ul să rămână actualizat. Nicio dependență nelistată la pas fără acord.
- Codul, comentariile, README-ul și ADR-urile sunt în engleză. Explicațiile pentru utilizator sunt în română.
- Testele care rulează modelele AI sau durează peste 5 secunde primesc `@pytest.mark.slow`.

---

## 1. Context și obiectiv

**TabStudio** e o aplicație desktop pentru Windows 10/11 x64 care rulează **100% local, offline**:

1. încarci un mp3/wav;
2. AI-ul separă instrumentele (stems);
3. chitara e transcrisă în tabulatură (TAB);
4. un player dark-mode redă audio-ul sincronizat cu un cursor pe TAB, cu viteză 0.5x / 0.75x / 1x fără schimbare de ton și cu mixer Mute/Solo.

**Ținta muzicală:** chitară electrică rock, adesea distorsionată.

**Proiectul e și portofoliu pe GitHub,** deci contează: cod curat, arhitectură explicabilă (ADR-uri), calitate măsurată (`docs/evaluation.md`).

**Distribuire:** GitHub Releases → `TabStudio-Setup-x.y.z.exe`, complet offline → iconiță pe Desktop.

**Cerințe minime:** Windows 10/11 x64, 8 GB RAM, ~3 GB spațiu liber. AI-ul rulează pe CPU. O melodie de 4 minute se procesează o singură dată; separarea surselor (Demucs) și transcrierea (Basic Pitch) domină durata (zeci de secunde până la câteva minute pe melodiile reale), apoi rezultatul rămâne în cache.

**Calculatorul de dezvoltare:** Python 3.11, Node 22, Git, Ryzen 5 3600, AMD RX 6600 XT (fără CUDA).

**Așteptare realistă:** TAB-ul generat e o **ciornă bună**, nu un TAB oficial. Calitatea se măsoară (Pasul 22), iar exportul `.gp` (Pasul 36) permite corectarea în TuxGuitar sau MuseScore.

---

## 2. Decizii fixe

| Domeniu | Decizie | Motiv |
|---|---|---|
| Mediu Python | Python 3.11 + **uv** + `uv.lock`. Rezolvat și verificat: torch 2.15.0+cpu, torchaudio 2.11.1+cpu, numpy 2.4.6, onnxruntime 1.32.0, beat_this fixat pe commit (ADR-0001). `uv` nu e în PATH: se rulează `python -m uv` | Build reproductibil și conflicte de versiuni vizibile imediat. |
| Separare | Demucs `htdemucs_6s`, apelat direct prin `get_model` + `apply_model` (fără CLI-ul demucs, fără citire audio prin torchaudio) | Are pistă de chitară dedicată. Evităm partea de I/O din torchaudio, aflată în curs de abandonare. |
| Transcriere | Basic Pitch 0.4.0, **doar backend ONNX** (fără TensorFlow; `tensorflow` eliminat prin `override-dependencies`, `uv pip check` raportează o singură incompatibilitate așteptată) (ADR-0001) | TensorFlow ar adăuga ~1 GB la build și e greu de împachetat. |
| Ritm | beat_this, postprocesare `minimal` (fără madmom, fără DBN), checkpoint local | madmom e greu de instalat și de împachetat. |
| Citire/scriere audio | `soundfile` (libsndfile: mp3/wav/flac/ogg) + `soxr` pentru reeșantionare. **Fără FFmpeg** (confirmat la Pasul 1: libsndfile 1.2.2 scrie și citește MP3, ADR-0001). | Scăpăm de un binar de ~100 MB și de întrebarea de licență GPL. |
| Format pe disc | FLAC 24-bit, 44.1 kHz, stereo | Fără pierderi, fără întârziere de encoder, aceleași eșantioane pentru analiză și pentru player. |
| Modele AI | Descărcate la **build** de `scripts/fetch_models.py` (cu verificare sha256) în `models/`. Nu stau în git. La rulare se încarcă doar de pe cale locală. | Instalare și rulare complet offline. |
| Procese | UI (`TabStudio.exe`) + worker (`tabstudio-worker.exe`, același CLI). Procesul UI **nu importă torch**. | UI pornește repede și rămâne fluid. Anularea înseamnă oprirea worker-ului. Un crash în AI nu dărâmă interfața. |
| Punte Python ↔ UI | Server HTTP local (Starlette + uvicorn) pe `127.0.0.1`, port aleator, token. pywebview doar deschide fereastra. | Audio-ul nu trece prin puntea JSON. Interfața se poate dezvolta și în Chrome. Header-ele COOP/COEP sunt posibile. **Confirmat** în Spike B: `crossOriginIsolated === true`, worklet + WASM + alphaTab funcționează pe același origin (ADR-0005). Cerințe: totul vine de la același server (fără CDN), iar CSP-ul nu interzice `unsafe-eval` / `wasm-unsafe-eval` (ADR-0003, ADR-0005). |
| Frontend | Vite + React + TypeScript strict. Fără biblioteci UI. | Rapid și ușor. |
| Randare TAB | alphaTab **`@coderline/alphatab` 1.9.0** (MPL-2.0), cu **player-ul alphaTab dezactivat** (ADR-0004) | Ceasul audio e al nostru. |
| Sincronizare | Un singur ceas: poziția din sursă raportată de AudioWorklet. **Harta de bătăi** e sursa de adevăr. Cursorul e calculat de noi, **nu** prin `syncPoints` din alphaTab, care vrea să dețină redarea (ADR-0004). | Elimină deriva dintre ceasuri. |
| Viteză | Un singur AudioWorklet: mixează pistele, apoi trece suma printr-**un singur** stretcher. Viteze discrete 0.5 / 0.75 / 1.0. Stretcher = **Signalsmith Stretch** (`signalsmith-stretch` 1.3.2, WASM, MIT), ocolit la exact 1.0x. Fișierul MIT se copiază în repo (nu se citește din `node_modules`). SoundTouch a fost respins: jitter de ±14 ms std la 0.5x, nu poate ține cursorul pe bătaie (ADR-0003). | Pistele rămân aliniate la eșantion. Costul de procesor e cel al unei singure piste. |
| Mixer | guitar, vocals, bass, drums, rest (pian + other), click (metronom, implicit pe mute) | Pista de pian din 6s e slabă, deci intră în „rest”. |
| Bibliotecă | SQLite = index care se poate reconstrui din folderele melodiilor (song.json e sursa de adevăr). | O singură sursă de adevăr. |
| Împachetare | PyInstaller `--onedir`, 2 exe care împart bibliotecile, **confirmat în Windows Sandbox, offline; Planul B nu e necesar** (ADR-0002). `dist` ≈ 1,3 GB. Installer-ul trebuie să includă `vcruntime140_threads.dll` (lipsește pe un Windows curat; `torch_cpu.dll` o importă). Inno Setup **per utilizator** (fără admin) | `--onefile` ar extrage 1,5 GB la fiecare pornire. Instalarea fără admin e mai simplă pentru prieten. |
| Limba interfeței | Engleză în MVP, textele centralizate în `src/i18n/en.ts` (româna e în backlog) | Portofoliu. Decizie deschisă: utilizatorul o poate schimba. |
| Licența repo-ului | MIT | — |

---

## 3. Arhitectura

```
┌──────────────── TabStudio.exe (procesul UI, ușor, fără torch) ────────────────┐
│  app.py ── pornește ──► server.py (Starlette, 127.0.0.1:<port>, token)        │
│     │                      ├─ /            frontend/dist (React + alphaTab)   │
│     │                      ├─ /api/*       bibliotecă, import, job-uri, setări│
│     │                      ├─ /api/jobs/*/events  (SSE: progres)              │
│     │                      └─ /media/*     stems .flac, song.alphatex         │
│     └── pywebview (WebView2) ──► http://127.0.0.1:<port>/?t=<token>          │
│                                                                               │
│  jobs.py ── subprocess ──► tabstudio-worker.exe process <fișier> --json-progress│
└───────────────────────────────────────────────────────────────────────────────┘
                                   │ stdout: linii JSON (§4.5)
                                   ▼
┌──────────────── tabstudio-worker.exe (procesul AI) ───────────────────────────┐
│ pipeline.py:  decode → separate → transcribe_raw → beats → build_song         │
│               (scumpe, în cache)                            (ieftin, mereu)   │
│ build_song = cleanup → quantize → fretboard → song.json + song.alphatex + click│
└───────────────────────────────────────────────────────────────────────────────┘

Frontend:  fetch FLAC → decodeAudioData → AudioWorklet [câștig per pistă → Σ → stretcher]
           poziția în sursă ──► timeToTick(harta de bătăi) ──► tickToCursor(pozițiile alphaTab) ──► cursor
```

---

## 4. Contracte (orice schimbare = acordul utilizatorului)

### 4.1 Structura repo-ului

```
/                          (rădăcina repo-ului = folderul cu plan.md)
  plan.md  progress.md  README.md  LICENSE  .gitignore  THIRD_PARTY_NOTICES.md
  docs/
    adr/NNNN-*.md
    evaluation.md
    01-guide-en.md 02-guide-ro.md 03-how-it-works-en.md
    04-deep-dive-en.md 05-how-it-works-ro.md 06-deep-dive-ro.md
    07-macbook-ro.md
  backend/
    pyproject.toml  uv.lock
    tabstudio/
      __init__.py  __main__.py  cli.py  paths.py  models.py
      song_model.py  audio_io.py  stages.py
      separation.py  transcription.py  cleanup.py  beats.py
      quantize.py  fretboard.py  click.py  alphatex.py  ascii_tab.py
      pipeline.py  library.py  server.py  jobs.py  app.py
      settings.py  guitar_presence.py  bass_track.py  winjob.py
    tests/
      support/synth.py      (generator audio sintetic, Pasul 3)
      support/guitarset.py  (parsare JAMS, metrici GuitarSet, Pasul 22)
      support/processes.py  (ajutoare procese, Pasul 51)
      golden/               (fișiere de referință pentru teste)
      test_*.py
  frontend/                 (din Pasul 26)
  models/                   (în .gitignore, umplut de scripts/fetch_models.py)
  scripts/  check_env.py  fetch_models.py  make_sync_fixture.py  evaluate.py  evaluate_guitarset.py  build.ps1
  spikes/   packaging/  sync/   (cod de explorare, poate fi șters după Faza 4)
  packaging/ tabstudio.spec  installer.iss  assets/
```

### 4.2 Folderul de date al utilizatorului

`paths.data_dir()` = `%LOCALAPPDATA%\TabStudio`. Variabila de mediu `TABSTUDIO_DATA_DIR` o suprascrie; testele folosesc mereu `tmp_path`.

```
TabStudio\
  library.db                  index SQLite (se poate reconstrui)
  settings.json               setări UI (Pasul 35)
  logs\app.log  logs\worker-<song_id>.log
  cache\numba\  cache\torch\  (NUMBA_CACHE_DIR, TORCH_HOME, setate de paths.configure_runtime_env())
  library\<song_id>\
    input.json                {source_filename, source_sha256, duration_sec, imported_at}
    audio\mix.flac            PCM canonic: 44.1 kHz, stereo, FLAC PCM_24
    stems\guitar.flac vocals.flac bass.flac drums.flac rest.flac click.flac
    analysis\other.flac       (pentru --guitar-source guitar+other / auto)
    analysis\guitar_presence.json  {guitar_rms, mix_rms, ratio, weak, source_used}
    analysis\notes_raw.json   ieșirea brută Basic Pitch
    analysis\beats.json       ieșirea brută beat_this
    song.json                 §4.4
    song.alphatex             generat din song.json
    stages\<stage>.done.json  marcaje de cache (§4.3)
```

- `song_id` = primele 16 caractere hex din sha256-ul **conținutului** fișierului de intrare.
- `paths.models_dir()`:
  - aplicație înghețată: `<folderul exe-ului>\models`;
  - dezvoltare: `<repo>\models`;
  - suprascris de variabila de mediu `TABSTUDIO_MODELS_DIR`.

### 4.3 Pipeline și cache

| Etapă | Tip | Intrare | Ieșire | Intră în cheie |
|---|---|---|---|---|
| `decode` | scumpă | fișierul utilizatorului | `audio/mix.flac`, `input.json` | sha-ul fișierului |
| `separate` | scumpă | `mix.flac` | `stems/{guitar,vocals,bass,drums,rest}.flac`, `analysis/other.flac` | model, shifts, overlap |
| `transcribe_raw` | scumpă | stems | `analysis/notes_raw.json` | source_used (`auto` rezolvat la `guitar` / `guitar+other` / `melodic` / `mix`; `mix` = tot mixul `audio/mix.flac`, când chitara nu e izolată: stem-ul `guitar` și varianta `melodic` sunt ambele slabe față de mix), pragurile Basic Pitch; audio-ul e procesat în bucăți de 20 s cu 1 s suprapunere, progresul e raportat la fiecare bucată |
| `beats` | scumpă | `mix.flac` sau `drums.flac` | `analysis/beats.json` | beat_source |
| `build_song` | ieftină, **rulează mereu** | notes_raw, beats | `song.json`, `song.alphatex`, `stems/click.flac` | — |

**Reguli de cache:**
- Cheia unei etape = sha256 al JSON-ului canonic `{stage, STAGE_VERSION, params, upstream_keys}`.
- Marcajul `stages/<stage>.done.json` = `{"key": ..., "outputs": [...], "created_at": ...}`.
- O etapă se sare **doar** dacă marcajul există, cheia coincide și toate ieșirile există.
- Ieșirile se scriu ca `*.tmp` și apoi se redenumesc cu `os.replace`. Marcajul se scrie **ultimul**.
- Orice schimbare de algoritm într-o etapă scumpă crește `STAGE_VERSION`.

**Ponderi pentru progresul total:** decode 2%, separate 70%, transcribe_raw 15%, beats 10%, build_song 3%.

### 4.4 song.json v1

```json
{
  "format_version": 1,
  "pipeline_version": "0.1.0",
  "song_id": "3fa9c2e17b0d4a55",
  "meta": { "title": "…", "artist": "…", "duration_sec": 241.3,
            "source_filename": "…", "created_at": "2026-12-11T10:00:00Z" },
  "tuning": { "name": "standard", "midi": [64, 59, 55, 50, 45, 40] },
  "audio": { "sample_rate": 44100,
             "stems": { "guitar": "stems/guitar.flac", "vocals": "stems/vocals.flac",
                        "bass": "stems/bass.flac", "drums": "stems/drums.flac",
                        "rest": "stems/rest.flac", "click": "stems/click.flac" } },
  "time_signature": [4, 4],
  "beat_map": { "tempo_bpm_median": 118.6,
                "beats": [ { "t": -0.31, "downbeat": true, "extrapolated": true },
                           { "t": 0.20,  "downbeat": false, "extrapolated": false } ] },
  "measures": [
    { "index": 0, "start_beat": 0,
      "events": [
        { "pos16": 0, "dur16": 4, "chord_name": "E5",
          "notes": [ { "string": 6, "fret": 0, "midi": 40, "t_onset": 0.21, "confidence": 0.82, "palm_mute": false },
                     { "string": 5, "fret": 2, "midi": 47, "t_onset": 0.21, "confidence": 0.77, "palm_mute": false } ] },
        { "pos16": 4, "dur16": 12, "chord_name": null, "notes": [] }
      ] }
  ]
}
```

**Invariante** (verificate de `song_model.validate()`):

1. **Corzi:** numerotate 1 (e subțire) … 6 (E gros). `tuning.midi[i]` corespunde corzii `i+1`. Acordaje: `standard` [64,59,55,50,45,40], `eb` [63,58,54,49,44,39], `dropd` [64,59,55,50,45,38].
2. **Bătăi:** `beat_map.beats` conține pătrimi cu `t` strict crescător. Bătăile extrapolate (pentru a completa prima și ultima măsură) au `extrapolated: true` și pot avea `t < 0` sau `t > duration`.
3. **Măsura de start:** măsura `m` acoperă bătăile `[start_beat, start_beat + beats_per_bar)`, cu `start_beat = m * beats_per_bar`.
4. **Măsura MVP:** `time_signature` e `[4,4]` sau `[3,4]`, aceeași pentru toată piesa.
5. **Evenimente:**
   - sunt sortate după `pos16`, contigue, fără suprapuneri;
   - suma `dur16` = `beats_per_bar * 4`;
   - `notes: []` înseamnă pauză;
   - `dur16 ∈ {1,2,3,4,6,8,12,16}` (3, 6 și 12 sunt valori cu punct).
6. **Fără legato peste bară în MVP:** o notă care ar trece peste bară se scurtează.
7. **Note:**
   - o singură notă per coardă într-un eveniment;
   - `midi == tuning.midi[string-1] + fret`;
   - `0 ≤ fret ≤ 24`;
   - `palm_mute` e mereu `false` în MVP (câmp pentru viitor).
8. **Legătura cu alphaTab:** fiecare eveniment devine exact un beat alphaTab, în aceeași ordine (vezi §4.7).

### 4.5 Protocolul worker-ului (stdout, câte un obiect JSON pe linie)

Comanda: `tabstudio process <fișier> --json-progress [--tuning standard|eb|dropd] [--guitar-source auto|guitar|guitar+other|melodic|mix] [--beat-source mix|drums] [--title T] [--artist A]`

```json
{"type":"stage","stage":"separate","state":"start"}
{"type":"progress","stage":"separate","fraction":0.42,"overall":0.31}
{"type":"stage","stage":"separate","state":"done","seconds":83.2}
{"type":"stage","stage":"separate","state":"skipped"}
{"type":"done","song_id":"3fa9c2e17b0d4a55"}
{"type":"error","code":"decode_failed","message":"…","log":"C:\\…\\worker-….log"}
```

- **Coduri de eroare:** `input_not_found`, `unsupported_format`, `too_long` (> 600 s), `decode_failed`, `model_missing`, `out_of_memory`, `internal`.
- **Coduri de ieșire:** 0 succes, 1 eroare (după linia `error`), 2 argumente invalide.
- Pe stdout apar **doar** linii JSON. Logurile pentru oameni merg pe stderr și în fișierul de log.

### 4.6 API-ul HTTP local

**Securitate:**
- ascultă doar pe `127.0.0.1`, pe un port primit de la sistem (bind pe portul 0);
- token aleator de 32 de octeți, cerut la `/api/*` și `/media/*` prin header-ul `X-TabStudio-Token` sau prin `?t=` (pentru SSE și media);
- header-ul `Host` trebuie să fie `127.0.0.1:<port>` **sau** `localhost:<port>`;
- toate răspunsurile poartă `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Resource-Policy: same-origin`, `X-Content-Type-Options: nosniff` și `Referrer-Policy: no-referrer`; răspunsurile `/api` au și `Cache-Control: no-store`.

| Metodă | Cale | Corp / Răspuns |
|---|---|---|
| GET | `/api/health` | `{ok, version}` |
| GET | `/api/diagnostics` | `{version, os, log_tail}` (ultimele 50 de linii din `app.log`) |
| GET | `/api/songs?q=` | `[{id,title,artist,duration_sec,created_at,tuning,last_position_sec,last_speed}]` |
| GET | `/api/songs/{id}` | song.json |
| PATCH | `/api/songs/{id}` | `{title?, artist?, last_position_sec?, last_speed?}` |
| DELETE | `/api/songs/{id}` | 204; 409 dacă rulează un import sau fișier blocat |
| POST | `/api/songs/{id}/reprocess` | `{tuning?, guitar_source?}` → `{job_id}`; 409 busy; 404 dacă nu există |
| POST | `/api/dialog/open-audio` | `{path: string \| null}` (dialog nativ pywebview); 503 dacă fereastra nu e gata |
| POST | `/api/import` | `{path, tuning, guitar_source, title?, artist?}` (`guitar_source` ∈ `auto\|guitar\|guitar+other\|melodic\|mix`) → `{job_id}`; 409 dacă rulează deja un job |
| GET | `/api/jobs/{job_id}/events` | SSE: mesajele din §4.5, plus `{"type":"cancelled"}`; keep-alive 15 s |
| POST | `/api/jobs/{job_id}/cancel` | 204 |
| GET/PUT | `/api/settings` | `{latency_offset_ms, default_tuning}` |
| POST | `/api/export` | corp binar + `?name=` → dialog „Save as” → `{saved_path \| null}`; 503 dacă fereastra nu e gata |
| GET/HEAD | `/media/{id}/{rel_path}` | fișiere `.flac`, `.json`, `.alphatex` din folderul melodiei; **Range suportat**; căi nevalide = 404 |

### 4.7 Motorul audio și sincronizarea

**Motorul audio:**
- `AudioContext({sampleRate: 44100, latencyHint: "interactive"})`, cu `resume()` la primul Play.
- La încărcare: `fetch` → `decodeAudioData` → `Float32Array` pe fiecare canal → transfer spre worklet. Toate pistele au aceeași lungime (cele mai scurte se completează cu zero).
- Worklet-ul ține: `srcPos` (în frame-uri sursă), `playing`, `speed`, `gains[]`. Pe fiecare bloc audio: Σ(pistă × câștig) → stretcher → ieșire.
- Worklet-ul raportează `{srcPosAudible, contextTime, speed, playing}` la fiecare 7 blocuri (~20 ms) (ADR-0004). `srcPosAudible` (în frame-uri sursă, 44,1 kHz) se calculează astfel (ADR-0004, §3):
  - la 1.0x (stretcher ocolit): `srcPosAudible = srcPos`;
  - cu Signalsmith: ieșirea întârzie cu o valoare **constantă de ~61 ms** de timp de ieșire, la toate vitezele (eroare medie 60,8 / 61,3 / 61,4 ms la 0.5 / 0.75 / 1.0x, std 0,4 ms), deci **`srcPosAudible = srcPos − viteză · 2680`** (2680 de cadre = 60,8 ms). După corecție: eroare medie 0,03..0,66 ms, std ~0,35 ms, derivă −0,01 ms/min pe 3 minute (ADR-0004, ADR-0003);
  - Signalsmith primește la fiecare bloc fereastra `[end − bufLen, end)`, cu `end = round(srcPos) + inputLatency` (`seek` + `process`); preset implicit: bloc 120 ms (60 ms latență de intrare + 60 ms de ieșire), nu presetul `cheaper` (ADR-0003).
- Ceasul pe firul principal: `songTime = srcPosAudible/44100 + (acum − contextTime − (outputLatency + baseLatency))·speed + latency_offset_ms/1000`, unde `acum` = `AudioContext.currentTime` interpolat cu `performance.now()` între salturile cuantei de randare (limitat la 50 ms) (ADR-0004). Măsurat în pane: panta ceasului 0.501 / 0.4996 s/s la 0.5x, fără pași înapoi, ceas înghețat în pauză.
- **Reguli pentru câștig:** dacă există cel puțin un Solo, câștigul efectiv e `vol` pentru pistele pe Solo și 0 pentru celelalte. Altfel, câștigul e 0 pentru pistele pe Mute și `vol` pentru restul. Pista click pornește pe Mute.
- **Seek:** mesaj spre worklet care resetează starea stretcher-ului (`reset()`); primele ~60 ms după seek sunt un scurt fade-in (ADR-0004). La pauză se raportează `srcPos` (ceasul sare ~60 ms·viteză înainte), iar la reluare apare un pas minuscul înapoi (~20 ms) până la primul raport „playing”; soluție: se ignoră rapoartele mai vechi decât ultimul mesaj `play` (ADR-0004, puncte deschise).
- **Supraveghere de securitate pentru motor** (ADR-0003, ADR-0005): worklet-ul compilează WASM și folosește `new Function`; răspunsurile poartă COOP/COEP/CORP (§4.6), iar un CSP, dacă se adaugă, trebuie să permită `'unsafe-eval'` / `'wasm-unsafe-eval'` pentru origin-ul aplicației. Orice resursă (fonturi, worklet, WASM, alphaTab) vine de la același server (`require-corp`). `/media` suportă **Range** (prin `FileResponse`), deși player-ul încarcă fișierele întregi.

**Cursorul** (funcții pure în `frontend/src/sync/`, testate cu vitest):
- `timeToTick(beatMap, t)`:
  - indexul fracționar de pătrime: `q = i + (t − beats[i].t)/(beats[i+1].t − beats[i].t)`, limitat la capete;
  - `tick = q · 960` (alphaTab folosește 960 de tick-uri pe pătrime).
- `tickToTime(beatMap, tick)`: inversa, folosită pentru click pe TAB → seek.
- `tickToCursor(beatBounds, tick)`:
  - caută beat-urile alphaTab vecine după tick și interpolează `x`;
  - dacă beat-ul următor e pe alt rând, interpolează până la capătul barei.
- `beatBounds` se construiește după randare din `boundsLookup`. **Sursa tick-ului este `beat.absolutePlaybackStart`** (ADR-0004): după `api.tex(...)` cu `staveProfile: Tab`, `boundsLookup.staffSystems[].bars[].bars[0].beats[]` dă un `BeatBounds` per beat alphaTex; `absolutePlaybackStart` e 0 la primul beat și 480 / 960 pentru optimi / pătrimi; x = `onNotesX`; geometria rândului vine din staff system. Click pe TAB: `lookup.getBeatAtPos(x, y)` + `tickToTime`.
- **Indexul bătăii din harta de bătăi = indexul pătrimii din partitură** (ADR-0004): `beat_map.beats` începe la prima bătaie a măsurii 0 și se întinde până la sfârșitul ultimei măsuri; pipeline-ul real extrapolează (fixture-ul se oprește pe ultimul downbeat, deci acolo ultima jumătate de bătaie e limitată la capăt). Pătrimile din harta de bătăi nu coincid 1:1 cu beat-urile alphaTab (fixture: 344 de pătrimi → 667 de beat-uri randate), de aceea `tickToCursor` caută după tick.
- **Tempo-ul din antetul alphaTex nu contează pentru sincronizare** (`\tempo` e informativ): tick-urile sunt pe pătrimi (960), iar timpul real vine din harta de bătăi (ADR-0004).

**Subsetul alphaTex verificat în Spike B** (alphaTab 1.9.0; `spikes/sync/public/fixture/song.alphatex` este fișierul de referință, ADR-0004; Pasul 17 nu folosește nimic în afara lui):
- antet: `\title "…"`, `\artist "…"`, `\tempo N`, `\tuning e4 b3 g3 d3 a2 e2`, apoi o linie `.`;
- notă: `fret.coardă.durată` (de exemplu `5.6.8`); acord: `(fret.coardă fret.coardă).durată` (de exemplu `(0.6 2.5).8`); pauză: `r.durată`; bară de măsură: `|`;
- fixture-ul folosește doar duratele `4` și `8`. Sintaxa pentru restul valorilor `dur16` permise (1, 2, 3, 6, 12, 16) **nu e acoperită de fixture** și se verifică la Pasul 17, înainte de a intra în golden.
- Cursorul e un element DOM mutat cu `transform` din `requestAnimationFrame`, **fără state React**.
- **Auto-scroll:** rândul curent stă la ~30% de sus. Dacă utilizatorul face scroll manual, auto-scroll-ul se suspendă 3 secunde.

### 4.8 Design tokens (`frontend/src/styles/tokens.css`)

| Token | Valoare | Folosire |
|---|---|---|
| `--bordo-50` | #FAEEF1 | text pe accente, evidențiere foarte deschisă |
| `--bordo-100` | #F3D9E0 | text secundar accentuat, iconițe active |
| `--bordo-500` | #A63A58 | cursorul TAB, slider activ |
| `--bordo-600` | #8C2C48 | hover pe butoane |
| `--bordo-700` | #74223A | culoarea principală: Play, selecție (doar suprafețe pline, cu text alb) |
| `--bordo-800` | #5C1B2E | stare apăsat |
| `--bordo-900` | #431322 | umbre, contururi |
| `--bg` | #141113 | fundalul aplicației |
| `--surface-1` / `--surface-2` | #1E1A1C / #292426 | panouri, carduri, mixer |
| `--text-1` / `--text-2` | #EDE6E8 / #A79DA1 | text principal / secundar |

Textul mic nu e niciodată `--bordo-700`. Fontul e Plus Jakarta Sans, inclus local (`@fontsource-variable/plus-jakarta-sans`).

**Așezarea elementelor:**
- sus, o bară compactă: Play/Pause │ seek + timp │ 0.5x 0.75x 1x │ loop (dezactivat în MVP);
- în centru, TAB-ul pe toată lățimea, cu rânduri care se înfășoară;
- în dreapta, mixer-ul pliabil;
- jos, o „pastilă” de navigare: Melodiile mele │ Import │ Setări │ Ajutor.

---

## 5. Pașii

Format: **Executant** · **Obiectiv** · **Creează/modifică** · **Context de citit** · **Specificație** · **Teste** · **Poarta** (criterii pe lângă G1–G8) · **În afara pasului**.

### Faza 0: Fundații și de-riscare

#### Pasul 1: Scheletul repo-ului, mediul Python, lockfile
- **Executant:** Sonnet (rezolvarea dependențelor e investigativă).
- **Obiectiv:** un mediu reproductibil cu toate dependențele AI care coexistă, fără TensorFlow și fără CUDA.
- **Creează:**
  - `.gitignore` (`.venv/`, `models/`, `node_modules/`, `dist/`, `build/`, `*.tmp`, `__pycache__/`);
  - `LICENSE` (MIT);
  - `README.md` (un paragraf + „work in progress”);
  - `backend/pyproject.toml`, `backend/uv.lock`;
  - `backend/tabstudio/__init__.py` (`__version__ = "0.1.0"`);
  - `backend/tabstudio/__main__.py` (temporar, afișează versiunea);
  - `backend/tests/test_smoke.py`;
  - `scripts/check_env.py`;
  - `docs/adr/0001-dependency-pins.md`.
- **Context de citit:** §2, §4.1.
- **Specificație:**
  - `git init`. Instalează uv dacă lipsește (`winget install astral-sh.uv`, cu acordul utilizatorului).
  - `requires-python = "==3.11.*"`.
  - `torch` și `torchaudio` din indexul CPU, prin `[[tool.uv.index]] name="pytorch-cpu" url="https://download.pytorch.org/whl/cpu" explicit=true` + `[tool.uv.sources]`.
  - Dependențe: `demucs==4.0.1`, `basic-pitch` (fără extra-ul tf), `beat_this` din git **fixat pe un hash de commit**, `soundfile`, `soxr`, `numpy`.
  - Dev: `pytest`, `ruff`.
  - Markerul `slow` declarat în `[tool.pytest.ini_options]`.
  - Constrângerile fiecărui pachet (demucs/torchaudio, numpy, basic-pitch) se citesc din metadatele lui și se rezolvă. Combinația aleasă se documentează în ADR-0001.
  - `check_env.py` afișează versiunile (python, torch, torchaudio, numpy, demucs, basic_pitch, beat_this, soundfile + `soundfile.__libsndfile_version__`, soxr, onnxruntime) și verifică:
    - (a) `torch.version.cuda is None`;
    - (b) `importlib.util.find_spec("tensorflow") is None`;
    - (c) soundfile scrie și citește înapoi un MP3 de 1 secundă (confirmă că nu avem nevoie de FFmpeg);
    - (d) toate pachetele se importă.

    Iese cu cod 0 sau 1 și afișează un mesaj clar.
- **Teste:** `test_smoke.py` importă `tabstudio` și verifică formatul versiunii.
- **Poarta:**
  - după `rm -r backend/.venv`, comenzile `uv sync --project backend` și `uv run --project backend python scripts/check_env.py` ies cu 0;
  - `uv pip check` nu raportează conflicte;
  - ADR-0001 conține versiunile fixate și motivele.
  - Dacă (c) eșuează: **stop**, iar utilizatorul decide (FFmpeg revine în plan).
- **În afara pasului:** descărcarea modelelor, orice cod de pipeline.

#### Pasul 2: Căi, descărcarea modelelor, încărcare offline
- **Executant:** Haiku (`paths.py`, `models.py`), Sonnet (`fetch_models.py`: URL-uri și sha256).
- **Creează:** `backend/tabstudio/paths.py`, `backend/tabstudio/models.py`, `scripts/fetch_models.py`, `backend/tests/test_paths.py`, `backend/tests/test_models_offline.py`.
- **Context de citit:** §4.1, §4.2, `backend/pyproject.toml`.
- **Specificație:**
  - `paths.py`: `is_frozen()`, `app_dir()`, `models_dir()`, `data_dir()`, `library_dir()`, `song_dir(song_id)`, `logs_dir()`, `db_path()`, `frontend_dir()`, `configure_runtime_env()`. Ultima setează `NUMBA_CACHE_DIR` și `TORCH_HOME` în `data_dir()/cache` și creează folderele.
  - `fetch_models.py` scrie în `models/`:
    - `demucs/` (fișierele `.th` și `.yaml` pentru `htdemucs_6s`);
    - `beat_this/final0.ckpt`;
    - `basic_pitch/nmp.onnx` (copiat din pachetul instalat);
    - `manifest.json` cu `{file, sha256, source_url, license}`.

    Scriptul e idempotent: la a doua rulare doar verifică sha-urile. Hash-urile se fixează în script după prima descărcare verificată.
  - `models.py`: `load_demucs()`, `basic_pitch_model_path()`, `load_beat_tracker()`. Toate citesc **doar** din `models_dir()`. Dacă lipsește ceva, aruncă `ModelMissingError` cu mesajul „run scripts/fetch_models.py”.
- **Teste:**
  - suprascrierea căilor prin variabile de mediu;
  - simularea modului înghețat (`monkeypatch` pe `sys.frozen` și `sys.executable`);
  - `test_models_offline` (slow): cu `socket.socket.connect` blocat și `TORCH_HOME` spre un folder temporar gol, toate cele trei modele se încarcă.
- **Poarta:**
  - a doua rulare a `fetch_models.py` nu descarcă nimic;
  - testele offline trec;
  - `models/` e ignorat de git;
  - licența fiecărui model e trecută în manifest.

#### Pasul 3: Generatorul de audio sintetic
- **Executant:** Haiku.
- **Creează:** `backend/tests/support/__init__.py`, `backend/tests/support/synth.py`, `backend/tests/test_synth.py`, `scripts/make_sync_fixture.py`.
- **Context de citit:** §4.4 (doar invariantele 2–5).
- **Specificație:**
  - `synth.py`:
    - `karplus_strong(midi, dur_sec, sr, seed)`;
    - `click(sr, accent)`;
    - `distort(x, drive)` (tanh);
    - `render(spec, sr=44100) -> (stems: dict[str, ndarray], truth: dict)`.
  - `spec` conține: `start_bpm`, `end_bpm` (rampă liniară de tempo), `beats_per_bar`, `pickup_beats`, `n_bars`, `notes: [(bar, pos16, dur16, midi)]`, `distortion`.
  - `truth` conține: timpii bătăilor, downbeat-urile, notele cu `t_onset`.
  - `make_sync_fixture.py` scrie în `spikes/sync/public/fixture/` o piesă de ~3 minute: `guitar.flac`, `drums.flac` (click-uri pe bătăi), `beats.json`, `song.alphatex`. Tempo-ul crește de la 100 la 130 BPM. alphaTex-ul e scris direct, cu un writer minimal ad-hoc.
- **Teste:**
  - la 120 BPM constant, bătăile sunt la 0,5 s ± 1 eșantion;
  - în rampă, intervalele scad monoton;
  - frecvența unei note Karplus-Strong e corectă în ±1% (vârful FFT);
  - rezultatele sunt deterministe pentru același seed.
- **Poarta:** fixture-ul există, iar utilizatorul îl ascultă și confirmă că sună a chitară + metronom.

#### Pasul 4: Spike A, împachetarea
- **Executant:** Sonnet + utilizatorul (Windows Sandbox).
- **Întrebarea:** Cele trei modele rulează într-o aplicație înghețată, pe un Windows curat, fără internet? Cât de mare e și cât de repede pornește?
- **Creează:** `spikes/packaging/spike_worker.py`, `spikes/packaging/spike.spec`, `spikes/packaging/sandbox.wsb`, `spikes/packaging/README.md`, `docs/adr/0002-packaging.md`.
- **Context de citit:** `backend/tabstudio/paths.py`, `backend/tabstudio/models.py`, §2.
- **Specificație:**
  - `spike_worker.py` primește un WAV de 10 s și rulează: Demucs → `guitar.wav`; Basic Pitch → numărul de note; beat_this → numărul de bătăi. Afișează un JSON cu timpii fiecărei etape și memoria maximă folosită.
  - Apelează `multiprocessing.freeze_support()` și `paths.configure_runtime_env()`.
  - Build PyInstaller `--onedir`, cu excluderi pentru fișierele `.lib` din `torch/lib`, testele, distributed și tensorboard.
  - `sandbox.wsb` are `<Networking>Disable</Networking>` și folderul `dist` montat read-only.
  - **Timebox: 2 sesiuni.** Dacă nu trece, se încearcă **Planul B** (Python portabil + `pythonw -m`) într-o sesiune.
- **Poarta:**
  - exe-ul iese cu 0 în Sandbox, offline, și produce rezultate plauzibile;
  - ADR-0002 notează:
    - dimensiunea `dist`;
    - pornirea la rece;
    - memoria maximă;
    - durata separării pe 10 s;
    - hook-urile și excluderile necesare;
    - decizia: PyInstaller sau Planul B.
- **Pregătire pentru utilizator:** activează funcția Windows „Windows Sandbox” (necesită drepturi de admin și restart).

#### Pasul 5: Spike B, sincronizarea
- **Executant:** Sonnet + utilizatorul (ascultă).
- **Întrebarea:** Pot un AudioWorklet cu un singur stretcher și un cursor propriu pe alphaTab să rămână sincronizate la 0.5x, 0.75x și 1x, pe tempo variabil, timp de 3 minute?
- **Creează:** `spikes/sync/` (Vite + TS vanilla): `index.html`, `src/main.ts`, `src/engine.worklet.ts`, `src/sync.ts`, `src/sync.test.ts`. Plus `docs/adr/0003-time-stretcher.md`, `docs/adr/0004-cursor-sync.md`, `docs/adr/0005-local-http-server.md`.
- **Context de citit:** §4.7, `spikes/sync/public/fixture/beats.json`.
- **Specificație:**
  - Fixarea versiunii alphaTab și verificarea subsetului alphaTex de care avem nevoie (titlu, tempo, acordaj, măsură, note `fret.coardă.durată`, acorduri, pauze, puncte). `song.alphatex` din fixture devine **fișier de referință (golden)**.
  - Motorul audio: două piste (guitar, drums) → câștiguri → Σ → stretcher.
  - Compararea stretcher-elor **Signalsmith Stretch** și **SoundTouch** pe sunet de chitară reală la 0.5x: calitate (urechea utilizatorului), CPU, latență, licență.
  - Cursorul propriu folosește `timeToTick` / `tickToCursor`. Click pe un beat → seek.
  - Un slider de corecție a latenței.
- **Teste:** vitest pentru `timeToTick`, `tickToTime` și `tickToCursor` (rampă de tempo, capete, schimbare de rând).
- **Poarta:**
  - (1) vitest trece;
  - (2) utilizatorul confirmă la fiecare viteză:
    - pistele nu sună cu flanging între ele;
    - după calibrare, cursorul trece peste linia bătăii odată cu click-ul;
    - seek, pauză și reluare păstrează sincronizarea;
    - după 3 minute nu există derivă perceptibilă;
  - (3) CPU-ul și memoria procesului WebView sunt notate;
  - (4) ADR-0003 (stretcher-ul ales), ADR-0004 (formula `srcPosAudible`, sursa tick-ului din alphaTab, alegerea între cursor propriu și syncPoints), ADR-0005 (serverul local, confirmat).

#### Pasul 6: Retrospectiva Fazei 0
- **Executant:** orchestratorul + utilizatorul.
- **Obiectiv:** deciziile din ADR-urile 0001–0005 se trec în §2 și §4 (mai ales §4.7 și subsetul alphaTex). Riscurile din §7 se actualizează.
- **Poarta:** utilizatorul aprobă `plan.md` actualizat. Abia apoi începe Faza 1.

### Faza 1: Backend (CLI)

#### Pasul 7: `song_model.py`
- **Executant:** Haiku.
- **Context de citit:** §4.4.
- **Specificație:**
  - dataclass-uri `frozen`: `Tuning`, `Beat`, `BeatMap`, `Note`, `Event`, `Measure`, `SongMeta`, `Song`;
  - constanta `TUNINGS` (standard, eb, dropd) și `ALLOWED_DUR16`;
  - `to_dict`, `from_dict`, `save_song(song, path)` (atomic), `load_song(path)` (respinge `format_version > 1`);
  - `validate(song) -> list[str]`, care verifică invariantele 1–7.
- **Teste:** dus-întors JSON identic; fiecare invariantă încălcată e detectată, cu un test separat pentru fiecare; valorile acordajelor.
- **Poarta:** fiecare invariantă din §4.4 are cel puțin un test negativ.

#### Pasul 8: `audio_io.py`
- **Executant:** Haiku.
- **Context de citit:** §4.2, `paths.py`, `tests/support/synth.py`.
- **Specificație:**
  - `decode_to_canonical(src, dst_flac, max_duration_sec=600) -> AudioInfo`: mono devine stereo; peste 2 canale se face downmix; soxr la calitate HQ; FLAC PCM_24; scriere atomică.
  - `read_audio(path) -> (np.ndarray[float32, (frames, 2)], sr)`.
  - `write_flac(path, data, sr)`.
  - `file_song_id(path) -> str`.
  - Erori: `UnsupportedFormatError`, `TooLongError`, `DecodeError`.
- **Teste:**
  - WAV mono la 48 kHz devine stereo la 44.1 kHz, cu durata păstrată ±1 ms;
  - un MP3 scris cu soundfile se decodează;
  - **o cale cu diacritice și spații** (`tmp_path/"Ștefan ăîâ"/"piesă 1.mp3"`);
  - un fișier prea lung aruncă eroarea potrivită;
  - un fișier corupt aruncă `DecodeError`;
  - id-ul e stabil.

#### Pasul 9: `stages.py`, cache-ul
- **Executant:** Haiku.
- **Context de citit:** §4.3.
- **Specificație:**
  - `stage_key(stage, version, params, upstream) -> str`;
  - clasa `StageStore(song_dir)` cu `is_done(stage, key)`, `mark_done(stage, key, outputs)`, `invalidate(stage)`, `atomic_write_bytes`, `atomic_write_json`.
- **Teste:**
  - cheia se schimbă când se schimbă parametrii, versiunea sau cheile din amonte;
  - o ieșire lipsă invalidează etapa;
  - fișierele `.tmp` sunt ignorate;
  - o excepție în mijlocul etapei nu lasă marcaj.

#### Pasul 10: `separation.py`
- **Executant:** Haiku. Sonnet verifică atent integrarea cu demucs.
- **Context de citit:** §4.2, §4.3, `models.py`, `audio_io.py`, ADR-0001.
- **Specificație:**
  - `separate(mix_path, song_dir, *, progress=None, threads=None, shifts=1, overlap=0.25) -> dict[str, Path]`.
  - Folosește `torch.inference_mode()` și `torch.set_num_threads(threads or max(1, nuclee_fizice − 1))`.
  - Ieșiri: `stems/{guitar,vocals,bass,drums}.flac`, `rest = piano + other`, `analysis/other.flac`.
  - Dacă vârful pe toate pistele depășește 1.0, **toate** pistele se scalează cu același factor, iar factorul se loghează.
  - Progresul se obține printr-un adaptor peste `tqdm` din `demucs.apply`. Adaptorul stă izolat într-o funcție și e testat.
- **Teste (slow):**
  - pe un mix sintetic de 5 s, ieșirile există și au aceeași lungime ca intrarea;
  - Σ pistelor are corelație > 0.9 cu mix-ul;
  - progresul e monoton și ajunge la 1.0.

#### Pasul 11: `transcription.py` (ieșirea brută)
- **Executant:** Haiku.
- **Context de citit:** §4.2, `models.py`, `audio_io.py`, `tests/support/synth.py`.
- **Specificație:**
  - `transcribe_raw(song_dir, *, guitar_source) -> list[RawNote]`, cu `RawNote(start, end, midi, amplitude)`.
  - Sursa (guitar sau guitar + other) se scrie ca WAV temporar în folderul melodiei.
  - Basic Pitch rulează pe modelul ONNX cu praguri permisive (onset 0.3, frame 0.2), pentru că filtrarea vine abia la Pasul 12.
  - Rezultatul se salvează în `analysis/notes_raw.json`.
- **Teste (slow):**
  - pe o melodie Karplus-Strong curată, F1 pe note (mir_eval, onset ±50 ms, înălțime exactă) ≥ 0.8;
  - `"tensorflow" not in sys.modules`.
- **Poarta (în plus):** se **profilează** durata Basic Pitch: pe 10 s de audio a durat 9,5–22,2 s în Sandbox (22,2 s la prima rulare, 9,5 s la a doua, încălzirea cache-urilor ONNX/numba) și e cea mai lungă etapă pe un clip scurt (ADR-0002). Rezultatul (timp pe fereastră de `predict()`, efectul încălzirii) intră în `progress.md`; se caută o accelerare doar dacă durata totală a unei melodii de 4 minute depășește bugetul de 3–20 de minute din §1.

#### Pasul 12: `cleanup.py` (rapid, pur)
- **Executant:** Haiku.
- **Context de citit:** §4.4 (invariantele 1 și 7).
- **Specificație:** `clean_notes(raw, tuning, params=CleanupParams()) -> list[NoteGroup]`, cu `NoteGroup(t, notes, chord_name)`. Regulile, în ordine:
  1. registrul **derivat din acordaj**: de la coarda cea mai groasă în gol până la coarda cea mai subțire + 22;
  2. durata minimă (60 ms) și amplitudinea minimă;
  3. notele cu onset la cel mult 30 ms distanță se grupează ca simultane;
  4. armonicele false (+12, +19, +24 peste o notă mai puternică din grup, sub un raport de amplitudine) se elimină;
  5. power chord-urile (rădăcină + 7, opțional + 12) primesc `chord_name` de forma `"X5"`;
  6. cel mult 6 note pe grup (se păstrează cele mai puternice).
- **Teste:**
  - un test per regulă, pe liste construite de mână;
  - D2 trece la `dropd` și e eliminat la `standard`;
  - o octavă reală, de amplitudine comparabilă, se păstrează.

#### Pasul 13: `beats.py`
- **Executant:** Haiku.
- **Context de citit:** §4.4 (invariantele 2–4), `models.py`, `tests/support/synth.py`.
- **Specificație:**
  - `detect_beats(song_dir, *, source="mix") -> RawBeats(beats, downbeats)` scrie `analysis/beats.json`.
  - `build_beat_grid(raw, duration) -> BeatGrid(beats_per_bar, beats: list[Beat], tempo_bpm_median)` (pur):
    - `beats_per_bar` = valoarea cea mai frecventă dintre intervalele dintre downbeat-uri, cu valori permise {3, 4}, implicit 4;
    - ancora e primul downbeat;
    - bătăile se grupează fix câte `beats_per_bar`;
    - bătăile se extrapolează înapoi și înainte ca să umple prima și ultima măsură.
- **Teste:**
  - (slow) pe fixture-ul cu rampă de tempo, F-measure (mir_eval.beat) ≥ 0.9;
  - (pur) un pickup de o bătaie produce 3 bătăi extrapolate în măsura 0;
  - măsura 3/4 e detectată;
  - downbeat-urile inconsistente cad pe valoarea implicită.

#### Pasul 14: `quantize.py`
- **Executant:** Haiku.
- **Context de citit:** §4.4.
- **Specificație:** `quantize(groups, grid) -> list[QMeasure]`.
  - Timpul devine pătrime fracționară prin interpolare liniară între bătăi, apoi `pos16 = round(q·4)`.
  - Durata unui grup ține până la următorul onset sau până la sfârșitul lui, care vine primul. Se alege cea mai mare valoare permisă care încape; restul devine pauză.
  - Nicio notă nu trece peste bară.
  - Două grupuri pe aceeași șaisprezecime se unesc (reuniunea notelor, maximum 6).
  - Golurile se umplu cu pauze, alegând lacom cea mai mare valoare permisă.
- **Teste:**
  - la 120 BPM, notele cunoscute ajung pe pozițiile așteptate;
  - pe rampa de tempo, la fel;
  - suma duratelor din fiecare măsură e corectă;
  - golurile devin pauze.

#### Pasul 15: `fretboard.py`
- **Executant:** Haiku. Sonnet verifică atent algoritmul.
- **Context de citit:** §4.4 (invariantele 1 și 7).
- **Specificație:**
  - `candidates(midi, tuning, max_fret=22)`.
  - Tabelul de forme pentru power chord-uri (rădăcina pe coarda 6, 5 sau 4: frete `r, r+2, r+2`).
  - `assign_positions(qmeasures, tuning, cost=FretCost()) -> list[Measure]` cu Viterbi:
    - stările unui eveniment = combinațiile valide (o notă pe coardă, deschidere ≤ 4 frete fără corzile în gol), primele 50 după costul static;
    - costul static = penalizare pe înălțimea fretului + penalizare pe deschidere − un mic bonus pentru coardă în gol;
    - costul de tranziție = |schimbarea poziției mâinii| × pondere;
    - poziția mâinii = cel mai mic fret nenul.
  - Dacă un acord e imposibil, se renunță la nota cea mai slabă. Algoritmul nu se oprește cu eroare.
- **Teste:**
  - pentatonica Mi minor în poziția 0 dă fretele cunoscute;
  - E5 → 0-2-2 pe corzile 6-5-4;
  - A5 → 0-2-2 pe corzile 5-4-3;
  - un riff repetat nu sare pe gât;
  - `validate()` trece pe ieșire.

#### Pasul 16: `ascii_tab.py`
- **Executant:** Haiku.
- **Specificație:** `render_ascii(song, width=100) -> str`. Fiecare rând are 6 linii (e B G D A E), bare `|`, o coloană per șaisprezecime (două pentru frete de două cifre), numerele măsurilor deasupra.
- **Teste:** fișier de referință (golden) pentru o melodie mică construită de mână.

#### Pasul 17: `alphatex.py`
- **Executant:** Haiku (Sonnet verifică sintaxa duratelor cu punct, vezi mai jos).
- **Context de citit:** §4.4, §4.7 (subsetul alphaTex), ADR-0004, `spikes/sync/public/fixture/song.alphatex`.
- **Specificație:** `to_alphatex(song) -> str`, folosind **doar** subsetul verificat în Spike B și descris în §4.7 (antet `\title`/`\artist`/`\tempo`/`\tuning` + `.`, note `fret.coardă.durată`, acorduri `(…).durată`, pauze `r.durată`, bare `|`) (ADR-0004). Antetul conține titlul, artistul, tempo-ul median și acordajul (tempo-ul e informativ, nu influențează sincronizarea). Fiecare eveniment produce exact un beat. Coarda din alphaTex e cea din §4.4 (1 = subțire … 6 = gros), ca în fixture. Sintaxa duratelor cu punct (`dur16` 3, 6, 12) și a lui 1, 2, 16 nu e în fixture: **Sonnet o verifică** randând un exemplu în alphaTab 1.9.0 (numărul de beat-uri randate = numărul de evenimente) înainte de a o fixa în golden. Fixture-ul din Pasul 3 devine golden pentru frazele deja acoperite.
- **Teste:**
  - fișier de referință (golden), inclusiv `spikes/sync/public/fixture/song.alphatex` ca sursă pentru frazele din subset;
  - numărul de beat-uri alphaTex = numărul de evenimente;
  - titluri cu ghilimele și diacritice sunt escapate corect.

#### Pasul 18: `click.py`
- **Executant:** Haiku.
- **Specificație:** `render_click(beat_map, duration_sec, sr=44100) -> ndarray`. Downbeat-urile sunt accentuate. Bătăile extrapolate cu `t < 0` sau `t > duration` se ignoră.
- **Teste:** vârfurile cad pe timpii bătăilor ±1 ms; lungimea e egală cu durata.

#### Pasul 19: `pipeline.py`
- **Executant:** Haiku. Sonnet verifică atent.
- **Context de citit:** §4.3, §4.5, semnăturile publice din pașii 7–18 (doar liniile `def` și `class`).
- **Specificație:**
  - `run_pipeline(input_path, opts: PipelineOptions, emit: Callable[[dict], None], stages=DEFAULT_STAGES) -> Song`.
  - Ordinea și cache-ul sunt cele din §4.3; `build_song` rulează mereu.
  - Mesajele respectă schema din §4.5, iar excepțiile se traduc în codurile de eroare.
  - Logul se scrie în `logs/worker-<song_id>.log`.
  - La final, `validate()` trebuie să întoarcă o listă goală.
- **Teste:**
  - cu etape false injectate: logica de sărire/refacere și secvența exactă a mesajelor;
  - erorile produc mesajul `error` cu codul corect;
  - (slow) pe fixture-ul de 10 s: prima rulare execută tot; a doua sare etapele scumpe și durează < 5 s; o schimbare de acordaj reface doar `build_song`.

#### Pasul 20: `library.py`
- **Executant:** Haiku.
- **Context de citit:** §4.2, §4.6 (câmpurile listei).
- **Specificație:**
  - tabelul `songs(id PK, title, artist, duration_sec, created_at, tuning, source_filename, last_position_sec DEFAULT 0, last_speed DEFAULT 1)`;
  - funcțiile `register(song)`, `list_songs(q=None)`, `get(id)`, `update(id, **fields)`, `delete(id)` (șterge întâi folderul, apoi rândul), `rebuild_index()`.
- **Teste:** CRUD; căutarea după titlu sau artist, fără diferență între litere mari și mici; reconstruirea după ștergerea `library.db`; ștergerea când folderul lipsește deja.

#### Pasul 21: `cli.py`
- **Executant:** Haiku.
- **Context de citit:** §4.5, semnăturile din pipeline, library și ascii_tab.
- **Specificație:** argparse cu comenzile:
  - `process` (`--print`, `--json-progress`, `--tuning`, `--guitar-source`, `--beat-source`, `--title`, `--artist`, `--force`);
  - `list`, `show <id>` (afișează TAB-ul ASCII), `delete <id> [--yes]`, `rebuild-index`.

  Progresul pentru oameni merge pe stderr. `__main__.py` apelează `cli.main()`.
- **Teste:** `main(argv)` cu un pipeline fals; codurile de ieșire 0/1/2; ieșirea `--json-progress` e JSON valid pe fiecare linie.

#### Pasul 22: Evaluarea
- **Executant:** Sonnet + utilizatorul.
- **Creează:** `scripts/evaluate.py`, `docs/evaluation.md`, `backend/tests/test_quality_regression.py` (slow).
- **Specificație:**
  - (a) Trei fixture-uri sintetice (note curate, riff cu power chord-uri distorsionat, rampă de tempo). Se măsoară: F1 pe note, F1 pe bătăi, acuratețea coardă/fret.
  - (b) Un subset GuitarSet (licență CC BY 4.0, descărcat în timpul dezvoltării). Algoritmul de fretboard primește notele corecte și se măsoară acuratețea coardă/fret față de adnotări.
  - (c) 1–2 melodii reale alese de utilizator. Ascultați `guitar.flac`, comparați TAB-ul ASCII cu un TAB cunoscut și treceți observațiile într-un checklist.
  - **Atenție, fixture-ul sintetic nu măsoară separarea:** stem-ul `guitar` al fixture-ului sintetic Karplus-Strong e aproape mut (RMS 0,00013), pentru că Demucs pune aproape toată energia pe `bass` (RMS 0,476) (ADR-0002). Cifrele din (a) arată corectitudinea algoritmilor din aval, **nu** calitatea transcrierii pe chitară reală. Evaluarea calității cere obligatoriu și audio real de chitară, adică (b) și (c). Tot aici se reevaluează calitatea Signalsmith pe chitară distorsionată reală, la 0.5x și 0.75x (ADR-0003).
- **Praguri inițiale** (le confirmă utilizatorul după prima măsurătoare):
  - fixture curat: F1 pe note ≥ 0.9;
  - fixture distorsionat: F1 pe note ≥ 0.7;
  - beat F ≥ 0.9.
- **Poarta:**
  - `evaluation.md` conține tabelul cu valorile de referință (baseline), cu **sursa** fiecărui rând (sintetic / GuitarSet / melodie reală) și o notă explicită că rândurile sintetice nu validează separarea;
  - cel puțin o melodie reală cu chitară (c) a fost procesată cu `guitar` și cu `guitar+other`, iar `guitar.flac` a fost ascultat de utilizator și nu e mut; dacă stem-ul e aproape mut, rezultatul se notează ca eșec de separare, nu ca scor de transcriere;
  - utilizatorul a ascultat o secvență de chitară reală la 0.5x și 0.75x și a notat dacă calitatea Signalsmith e acceptabilă (în caz contrar, se revine la decizia din ADR-0003);
  - testul de regresie pică dacă oricare valoare scade cu mai mult de 0.02;
  - utilizatorul a rulat `python -m tabstudio process <melodie> --print` și a acceptat rezultatul ca punct de plecare.

### Faza 2: Aplicația desktop

#### Pasul 23: `server.py`
- **Executant:** Haiku. Sonnet verifică atent securitatea.
- **Context de citit:** §4.6, `paths.py`.
- **Specificație:**
  - `create_app(token, port)` construiește aplicația Starlette, cu middleware pentru token, Host, COOP/COEP/CORP și `no-store` pe `/api`;
  - servește static `frontend_dir()`;
  - `/api/health`;
  - `/media` cu rezolvare sigură a căilor (fără `..`, doar extensiile permise, doar în folderul melodiei);
  - `start_server() -> ServerHandle(port, token)`: deschide un socket pe `127.0.0.1:0` și pornește uvicorn pe acel socket într-un fir separat;
  - dependențe noi: `starlette`, `uvicorn`, plus `httpx` pentru dezvoltare.
- **Teste:**
  - 401 fără token, 403 cu un Host greșit;
  - traversarea căilor e blocată;
  - header-ele sunt prezente;
  - media servește corect un `.flac`.

#### Pasul 24: `jobs.py` + API-ul de bibliotecă și import
- **Executant:** Haiku.
- **Context de citit:** §4.5, §4.6, `server.py`, semnăturile din `library.py`.
- **Specificație:**
  - `JobManager`, cu un singur job o dată;
  - pornește worker-ul: înghețat, `tabstudio-worker.exe`; în dezvoltare, `sys.executable -m tabstudio`; cu `CREATE_NO_WINDOW`;
  - un fir citește stdout, iar mesajele ajung într-o coadă spre SSE;
  - anularea oprește procesul și emite `cancelled`. Cache-ul rămâne, deci un import reluat continuă de unde a rămas;
  - la `done`, melodia se înregistrează în bibliotecă;
  - endpoint-urile din §4.6, fără `dialog` și `export`.
- **Teste:**
  - un worker fals (un script care emite linii predefinite) produce exact acel flux SSE;
  - anularea oprește procesul;
  - o linie invalidă se loghează și se ignoră;
  - 409 la un al doilea import.

#### Pasul 25: `app.py` (fereastra)
- **Executant:** Haiku.
- **Context de citit:** §3, `server.py`, `paths.py`.
- **Specificație:**
  - `main()` apelează `configure_runtime_env()`, configurează logarea în `app.log` (cu rotație) și asigură o singură instanță (mutex numit, cu mesaj și ieșire dacă aplicația rulează deja);
  - setează `SetCurrentProcessExplicitAppUserModelID`;
  - pornește serverul și deschide fereastra pywebview „TabStudio” (minimum 1100×700, fundal `#141113`, `gui="edgechromium"`) la URL-ul cu token;
  - implementează `/api/dialog/open-audio` (filtru mp3/wav/flac/ogg) și `/api/export`.
- **Teste:** compunerea URL-ului și a filtrelor. Restul se verifică manual, după checklist-ul din progress.md.
- **Verificare manuală în plus** (ADR-0005): în WebView2, nu doar în Chrome, `crossOriginIsolated === true`, `AudioContext` la 44,1 kHz funcționează, iar worklet-ul cu WASM se încarcă (spike-ul a rulat într-un pane Chromium și în browserul utilizatorului, nu în pywebview).

#### Pasul 26: Scheletul frontend-ului
- **Executant:** Haiku.
- **Context de citit:** §4.6, §4.8.
- **Specificație:**
  - Vite + React + TS strict, ESLint, Vitest; scripturile `dev`, `build`, `test`, `lint`, `typecheck`;
  - proxy în Vite spre serverul Python, pentru dezvoltare;
  - `tokens.css` și fontul inclus local;
  - componentele `TopBar`, `TabArea`, `MixerPanel` (pliabil) și `BottomNav` (pastila), cu așezarea din §4.8;
  - `api/client.ts` citește tokenul din URL;
  - `i18n/en.ts`.
- **Poarta:** build-ul trece; utilizatorul confirmă vizual așezarea (captură de ecran); regula de contrast e respectată.

#### Pasul 27: `TabView` (alphaTab)
- **Executant:** Haiku. Sonnet verifică.
- **Context de citit:** §4.7, ADR-0004.
- **Specificație:**
  - alphaTab cu plugin-ul de Vite: afișare doar TAB, culori dark, player dezactivat, încărcare lazy;
  - alphaTab 1.9.0, `staveProfile: Tab`;
  - încarcă `/media/<id>/song.alphatex`;
  - după randare, construiește `beatBounds` din `boundsLookup`, cu tick = `beat.absolutePlaybackStart` (ADR-0004);
  - verifică invariantul „numărul de beat-uri alphaTab = numărul de evenimente”; dacă nu se respectă, afișează o eroare vizibilă.
- **Teste:** `buildBeatBounds` pe date simulate.

#### Pasul 28: Motorul audio
- **Executant:** Sonnet (port din Spike B).
- **Context de citit:** §4.7, ADR-0003, ADR-0004, ADR-0005, `spikes/sync/src/*`.
- **Specificație:** `audio/engine.ts` + `audio/engine.worklet.ts` cu metodele `load(stems)`, `play()`, `pause()`, `seek(sec)`, `setSpeed(s)`, `setTrack(name, {vol, mute, solo})` și evenimentul `onClock`.
  - Stretcher-ul: **fișierul Signalsmith (MIT) se copiază în repo** (folder de fixat la acest pas, cu notița de licență trecută la `THIRD_PARTY_NOTICES.md`); nu se citește din `node_modules` și nu se extrage textul cu `new Function` din pachet, cum făcea spike-ul (ADR-0003). Motivul: pachetul npm expune doar un nod bazat pe buffer, care își deține intrările și nu permite mixarea pistelor în worklet.
  - Bypass exact la 1.0x; preset implicit cu bloc de 120 ms; seek = `reset()` (ADR-0003, ADR-0004).
  - `srcPosAudible = srcPos − viteză · 2680` cu Signalsmith și `= srcPos` la 1.0x, raport la fiecare 7 blocuri (~20 ms), `songTime` ca în §4.7 (ADR-0004). Constanta 2680 are un test de regresie: banc offline cu `OfflineAudioContext` pe pista de click (metoda din `spikes/sync/src/bench.ts`), eroarea medie sub 1 ms.
  - Rapoartele mai vechi decât ultimul `play` se ignoră (pasul înapoi de ~20 ms la reluare, ADR-0004).
  - Aplicația servește worklet-ul și WASM-ul de la același origin; fără CSP care interzice `unsafe-eval` / `wasm-unsafe-eval` (ADR-0003, ADR-0005).
- **Teste:** regulile Mute/Solo și estimatorul de ceas (funcții pure).

#### Pasul 29: Cursorul și auto-scroll-ul
- **Executant:** Sonnet (port din Spike B).
- **Specificație:** §4.7. Bucla requestAnimationFrame, auto-scroll-ul cu suspendare la scroll manual, click pe beat → seek (`lookup.getBeatAtPos(x, y)` + `tickToTime`). Cursorul propriu, nu `syncPoints` (ADR-0004). Sursa tick-ului: `beat.absolutePlaybackStart`; indexul bătăii din `beat_map` = indexul pătrimii din partitură, deci harta începe la prima bătaie a măsurii 0 (ADR-0004).
- **Teste:** funcțiile din `sync/`, copiate împreună cu testele lor din Spike B (18 teste vitest în spike, dintre care 16 pentru `sync.ts`: rampă de tempo, capete, schimbare de rând, ADR-0004).

#### Pasul 30: Bara de transport
- **Executant:** Haiku.
- **Specificație:** Play/Pause (și tasta Space), slider de seek, timpul curent / total, butoanele 0.5x 0.75x 1x (activ în `--bordo-700`), tastele `[` și `]` pentru viteză.
- **Teste:** logica de formatare a timpului și maparea tastelor.

#### Pasul 31: Mixer-ul
- **Executant:** Haiku.
- **Specificație:** pistele guitar, vocals, bass, drums, rest și click (click pornește pe Mute), fiecare cu M, S și volum. Panoul se pliază.
- **Teste:** reducer-ul de stare al mixer-ului.

#### Pasul 32: Verificarea de integrare a sincronizării
- **Executant:** Sonnet + utilizatorul.
- **Poarta:** checklist-ul semnat de utilizator:
  - pe o melodie reală procesată și pe fixture, la cele 3 viteze: seek, Mute/Solo în timpul redării;
  - 5 minute de redare fără derivă;
  - CPU-ul și memoria WebView2 notate în `progress.md`.

### Faza 3: Experiența de utilizare

#### Pasul 33: Fluxul de import
- **Executant:** Haiku.
- **Specificație:**
  - dialogul nativ;
  - un modal de opțiuni: titlu și artist (precompletate din numele fișierului), acordaj, sursa chitarei;
  - un modal de progres (SSE) care arată etapa și procentul, cu buton Cancel;
  - un mesaj de eroare clar pentru fiecare cod din §4.5;
  - la final, melodia se deschide automat.

#### Pasul 34: Fereastra „Melodiile mele”
- **Executant:** Haiku.
- **Specificație:** modal centrat peste TAB-ul estompat. Lista e numerotată (titlu, artist, durată, dată), are un filtru pe client, butoane Open și Delete (cu confirmare) și o stare pentru listă goală.

#### Pasul 35: Setări
- **Executant:** Haiku.
- **Specificație:**
  - corecția de latență între −150 și +150 ms, cu un asistent de calibrare (pornește metronomul, utilizatorul ajustează);
  - acordajul implicit;
  - salvare prin `/api/settings`.

#### Pasul 36: Export `.gp` și diagnostic
- **Executant:** Haiku.
- **Specificație:**
  - `Gp7Exporter` din alphaTab produce octeții, trimiși la `POST /api/export`;
  - în Ajutor, butonul „Copy diagnostics” copiază versiunea, sistemul de operare și ultimele 50 de linii din log.

### Faza 4: Împachetare și lansare

#### Pasul 37: Build-ul
- **Executant:** Sonnet.
- **Context de citit:** ADR-0002, `spikes/packaging/*`.
- **Specificație:**
  - `packaging/tabstudio.spec` cu două exe-uri (`TabStudio.exe` fără consolă, `tabstudio-worker.exe` cu consolă) care împart același `COLLECT`, plus `frontend/dist` și `models/`. Planul B nu e necesar (ADR-0002); se pornește de la `spikes/packaging/spike.spec`;
  - din spike, obligatoriu: `collect_data_files` + `collect_dynamic_libs` pentru librosa, lazy_loader, resampy, demucs, beat_this, basic_pitch, pretty_midi, soundfile, soxr, onnxruntime, numba, torchaudio; `collect_submodules` pentru tabstudio, librosa, demucs, beat_this, basic_pitch; `pkg_resources` ca hidden import (cere `setuptools<81`); excluderi pentru tensorboard, tensorflow, tkinter, matplotlib, IPython, pytest, sphinx, `torch.distributed._tensor`, fișierele `.lib` și `torch/include`; **`torch.testing` NU se exclude**; `multiprocessing.freeze_support()` întâi, apoi `paths.configure_runtime_env()` înainte de numba/torch (ADR-0002);
  - **`vcruntime140_threads.dll`** se copiază din `System32` în bundle (`torch_cpu.dll` o importă; un Windows curat nu o are; fără ea, `shm.dll` din torch pică cu `WinError 126`) (ADR-0002);
  - **deduplicarea `torch_cpu.dll`** (295 MB, apare de două ori, identic, în `_internal/` și `_internal/torch/lib/`): se investighează și se elimină copia în plus, cu verificare în Sandbox că worker-ul pornește (ADR-0002);
  - PyInstaller nu e încă în `pyproject.toml`/`uv.lock` (rulat prin `uv run --with`): se decide aici dacă se fixează într-un grup de dependențe `packaging` (ADR-0002, care trimitea această decizie la „Pasul 38”, dar build-ul e la Pasul 37);
  - `scripts/build.ps1`: `npm ci` → `npm run build` → `uv sync` → `fetch_models` (verificarea sha) → PyInstaller.
- **Poarta:** `dist` rulează local de la cap la coadă; dimensiunea e notată (referință din spike: 1,3 GB, din care ~1,2 GB `_internal` și 130 MB modele; pornire la rece ~10 s până la `import_core`, vârf de memorie ~1,26 GB, ADR-0002); worker-ul rulează cu doar `<folderul exe>\models` și un `%LOCALAPPDATA%` scriptibil.

#### Pasul 38: Installer-ul
- **Executant:** Sonnet.
- **Specificație:** `packaging/installer.iss`:
  - `PrivilegesRequired=lowest`, instalare în `{localappdata}\Programs\TabStudio`;
  - iconiță pe Desktop (bifată implicit), intrare în meniul Start, dezinstalare;
  - verifică WebView2 în registry și, dacă lipsește, rulează installer-ul standalone inclus;
  - include `vcruntime140_threads.dll` (sau redistributabilul VC++): fără ea, worker-ul nu pornește pe un Windows curat (ADR-0002); `dist` de ~1,3 GB (cu `torch_cpu.dll` de 295 MB deduplicat la Pasul 37) determină dimensiunea installer-ului, care se notează după compresie (ADR-0002);
  - la dezinstalare întreabă dacă șterge biblioteca (implicit o păstrează);
  - compresie LZMA2 ultra, solid.

#### Pasul 39: Testul pe o mașină curată
- **Executant:** Sonnet + utilizatorul.
- **Poarta:** checklist-ul `docs/release-checklist.md` trecut în Windows Sandbox **offline**: instalare, pornire, import (fixture + o melodie reală), redare, dezinstalare. Plus un test pe un al doilea PC real (al prietenului).

#### Pasul 40: Documentația în engleză
- **Executant:** Haiku (texte), Sonnet (verificare).
- **Specificație:**
  - `README.md`: ce face și de ce, capturi/GIF, download, nota despre SmartScreen, diagrama, cifrele de evaluare, limitările, cum se construiește din sursă;
  - `docs/01-guide-en.md`, `03-how-it-works-en.md`, `04-deep-dive-en.md`;
  - indexul ADR;
  - `THIRD_PARTY_NOTICES.md`: torch, demucs, basic-pitch, beat_this, modelele, alphaTab (MPL-2.0), stretcher-ul, Plus Jakarta Sans (OFL), pywebview, Starlette, uvicorn, soundfile/libsndfile, soxr, WebView2.

#### Pasul 41: Documentația în română
- **Executant:** Haiku.
- **Specificație:** `docs/02-guide-ro.md`, `05-how-it-works-ro.md`, `06-deep-dive-ro.md`, traduse din variantele în engleză deja aprobate.

#### Pasul 42: Release v0.1.0
- **Executant:** orchestratorul + utilizatorul (publicarea o face sau o aprobă utilizatorul).
- **Specificație:** tag-ul `v0.1.0`, un GitHub Release cu `TabStudio-Setup-0.1.0.exe` + `SHA256SUMS.txt` și note de lansare.

---

### Faza F: Calitatea TAB-ului (43–46)

> Prioritatea 1 din 2026-12-14, după evaluarea GuitarSet (baseline în `docs/evaluation.md`). Regula fazei: **reglajul se face doar pe train, holdout-ul se atinge o singură dată, la raportare.** Dacă o cifră nu atinge ținta, se raportează cifra reală și se propune pasul următor; pragul **nu** se coboară ca să treacă.

#### Pasul 43: Banc de reglaj train/holdout
- **Executant:** Haiku (scriptul); orchestratorul verifică diff-ul și rulează poarta.
- **Obiectiv:** un split determinist care face reglajul verificabil și imposibil de „vrăjit” pe holdout.
- **Creează/modifică:** `scripts/evaluate_guitarset.py` (`--tune`, `--split`, `--split-seed`), `backend/tests/support/guitarset.py` (split determinist), `backend/tests/test_guitarset_support.py`, `docs/evaluation.md` (secțiunea „Tuning protocol”).
- **Context de citit:** `scripts/evaluate_guitarset.py`, `backend/tests/support/guitarset.py`, `backend/tests/test_guitarset_support.py`, secțiunea GuitarSet din `docs/evaluation.md`.
- **Specificație:**
  - split determinist 50/50 pe cele 30 de fragmente din `select_subset`, cu echilibru pe `kind` (comp/solo) și pe jucător; cheia de sortare e id-ul fragmentului, nu ordinea din filesystem;
  - `--tune` caută parametri **doar** pe train (candidat → metrici → următorul candidat), iar la final raportează o singură dată holdout-ul; ieșirea JSON conține cheile `train` și `holdout`;
  - fără `--tune`, comportamentul actual rămâne (toate cele 30, ca baseline de regresie);
  - `docs/evaluation.md` capătă secțiunea „Tuning protocol” (split, seed, ce se reglează, ce nu are voie să atingă holdout-ul) și tabelul train/holdout.
- **Teste:**
  - split identic la două rulări și independent de ordinea listării folderului;
  - niciun fragment nu apare în ambele jumătăți; ambele au comp și solo;
  - `--tune` nu citește holdout-ul în bucla de căutare (holdout fals care aruncă dacă e atins).
- **Poarta:** valorile actuale se regenerează la ±0,01 față de tabelul din `docs/evaluation.md`; holdout-ul nu e atins de reglaj; secțiunea „Tuning protocol” există.
- **În afara pasului:** orice schimbare de algoritm (pașii 44–46).

#### Pasul 44: Tempo și downbeat
- **Executant:** Haiku; Sonnet verifică algoritmul (scorul și alegerea grilei).
- **Obiectiv:** tempo ales după un scor muzical (nu după plauzibilitate), downbeat confirmat din armonie.
- **Creează/modifică:** `backend/tabstudio/beats.py`, `backend/tabstudio/pipeline.py`, `backend/tests/test_beats.py`, `backend/tests/test_pipeline.py` (doar testele atinse).
- **Context de citit:** `backend/tabstudio/beats.py`, `backend/tabstudio/pipeline.py` (doar `_build_song_stage` și apelul din etapa `beats`), `backend/tests/test_beats.py`, secțiunea GuitarSet din `docs/evaluation.md`, §4.4 (invariantele 2–4).
- **Specificație:**
  - candidați de tempo ×0,5 / ×1 / ×2 din bătăile tracker-ului, plus grila constantă (tempo median);
  - scor per candidat din (a) cât din onesturile de note cad pe grilă și (b) câte schimbări de acord cad pe downbeat; alegerea între grila tracker-ului și cea constantă se face după scor, cu o marjă minimă ca să nu oscileze;
  - downbeat-urile se confirmă/mută din schimbările de armonie (croma basului, `bass_track`); dacă dovada lipsește, rămân cele ale tracker-ului;
  - `analysis/beats.json` rămâne ieșirea brută a tracker-ului; logica nouă e pură și testabilă (fără audio în teste).
- **Teste:** pe bătăi sintetice cu tempo dublu/înjumățat se alege ×1; o schimbare de acord pe offbeat nu mută downbeat-ul; comp (acompaniament regulat) nu regresează.
- **Poarta:** beat F solo ≥ 0,75 (de la 0,5872); eroare tempo ≤ 5% (de la 14,67%); comp nu scade sub 0,97 (de la 0,9814); fixture-urile sintetice din `backend/tests/test_quality_regression.py` nu scad.
- **În afara pasului:** cleanup, fretboard, schimbarea formatului `beats.json`.

#### Pasul 45: Note și sursa de transcriere
- **Executant:** Haiku; Sonnet verifică regula `auto`.
- **Obiectiv:** mai puține note false și o alegere `auto` calibrată pe date, fără să strice fragmentele bune.
- **Creează/modifică:** `backend/tabstudio/cleanup.py` (`CleanupParams`), `backend/tabstudio/transcription.py` (pragurile Basic Pitch), `backend/tabstudio/guitar_presence.py` (`WEAK_RATIO`), testele lor.
- **Context de citit:** `backend/tabstudio/cleanup.py` (doar `CleanupParams` și `clean_notes`), `backend/tabstudio/transcription.py` (doar constantele și `transcribe_raw`), `backend/tabstudio/guitar_presence.py` (doar `WEAK_RATIO` și `resolve_guitar_source`), secțiunea GuitarSet din `docs/evaluation.md`.
- **Specificație:**
  - valorile noi (praguri de cleanup, `ONSET_THRESHOLD`/`FRAME_THRESHOLD`, `WEAK_RATIO`) se caută **doar pe train** prin `--tune`; se fixează în cod, cu valorile vechi în docstring;
  - regula `auto` (`resolve_guitar_source`) se calibrează pe train pe melodiile din GuitarSet plus melodiile reale existente; pragul „chitară slabă” devine o valoare calibrată, nu provizorie;
  - orice schimbare de algoritm într-o etapă scumpă (`transcribe_raw`) crește `STAGE_VERSION`;
  - niciun fragment nu are voie să scadă cu mai mult de 0,03 față de baseline.
- **Teste:** un fragment curat rămâne curat; pragul `auto` e testat pe valori de RMS simulate (chitară tare/slabă/absentă); `CleanupParams` nou e folosit implicit.
- **Poarta:** F1 note ≥ 0,70 (de la 0,6228); niciun fragment nu scade cu > 0,03; cleanup nu mai strică mai mult de 1/30 de fragmente (azi 3/30).
- **În afara pasului:** fretboard, beat tracking.

#### Pasul 46: Fretboard
- **Executant:** Haiku; Sonnet verifică algoritmul.
- **Obiectiv:** poziția aleasă să semene cu ce ar cânta un chitarist: aceeași coardă în frază, poziție de mână, ancorare pe bas.
- **Creează/modifică:** `backend/tabstudio/fretboard.py`, `backend/tabstudio/quantize.py` (doar dacă e nevoie de informația de frază), testele lor.
- **Context de citit:** `backend/tabstudio/fretboard.py`, `backend/tests/test_fretboard.py`, `backend/tabstudio/quantize.py` (doar `QMeasure`/`QEvent`), secțiunea GuitarSet din `docs/evaluation.md`.
- **Specificație:**
  - cost nou „continuitatea corzii” (aceeași coardă ca la nota precedentă din frază e mai ieftină) și prior de poziție a mâinii în locul „fret cât mai mic”;
  - ancorare pe bas: nota cea mai joasă ține rădăcina pe coarda pe care o folosește basul;
  - ponderile (`FretCost`) se reglează pe train prin `--tune`, nu pe holdout;
  - `validate()` trece pe ieșire; niciun acord nu devine imposibil.
- **Teste:** un riff repetat rămâne pe aceeași poziție; pentatonica în poziția 0 nu sare pe gât; E5/A5 rămân 0-2-2; un pasaj cu bas ancorat alege rădăcina pe coarda basului.
- **Poarta:** coardă/tastă ≥ 0,55 pe flux complet și ≥ 0,65 cu note perfecte (de la 0,3041 / 0,4378).
- **În afara pasului:** model învățat (TabCNN/FretNet), editor de TAB.

---

### Faza G: Fluxuri de utilizare (47–50)

#### Pasul 47: Salvare/restaurare poziție și viteză
- **Executant:** Haiku.
- **Obiectiv:** melodia se redeschide exact de unde a rămas, la viteza la care a rămas.
- **Creează/modifică:** `frontend/src/player/usePlayer.ts`, `frontend/src/components/TabArea.tsx` (sau `App.tsx`), `frontend/src/api/client.ts` (`patchSong`), testele lor.
- **Context de citit:** `frontend/src/player/usePlayer.ts`, `frontend/src/api/client.ts`, `backend/tabstudio/server.py` (doar `PATCH /api/songs/{id}`), §4.6.
- **Specificație:**
  - PATCH trimis la pauză, la schimbarea vitezei (debounce ~1 s) și la închiderea ferestrei / schimbarea melodiei (`visibilitychange`, `pagehide`, `beforeunload` — fără `await` blocant);
  - la deschidere, `last_position_sec` și `last_speed` se aplică înainte de primul Play; un `last_speed` invalid cade pe 1x; poziția se limitează la durata melodiei;
  - erorile de rețea nu blochează redarea (best effort, logate o singură dată).
- **Teste:** reducer/hook cu API fals: pauză → PATCH cu poziția; viteză → PATCH cu viteza; deschidere → seek la poziția salvată; poziție peste durată → limitată.
- **Poarta:** vitest, typecheck, lint, build; verificat real în browser pe serverul Python: pauză, închidere, redeschidere → aceeași poziție și viteză.
- **În afara pasului:** persistarea în afara `library.db` (Pasul 52).

#### Pasul 48: Reprocess din „Melodiile mele”
- **Executant:** Haiku.
- **Obiectiv:** o melodie importată se poate reface cu altă sursă de chitară sau alt acordaj, din cache, fără re-separare; melodiile vechi primesc `guitar_presence.json`.
- **Creează/modifică:** `backend/tabstudio/server.py` (endpoint aditiv `POST /api/songs/{id}/reprocess`), `frontend/src/components/LibraryModal.tsx`, `frontend/src/api/client.ts`, `frontend/src/i18n/en.ts`, testele lor.
- **Context de citit:** `backend/tabstudio/server.py` (doar rutele `/api/songs` și `/api/import`), `backend/tabstudio/jobs.py` (doar `ImportJob`/`ImportOptions`), `frontend/src/components/LibraryModal.tsx`, `frontend/src/api/client.ts`, §4.5, §4.6.
- **Specificație:**
  - corp `{tuning?, guitar_source?}` → `{job_id}`; 404 dacă melodia lipsește, 409 dacă rulează deja un job; calea de intrare vine din `input.json` (`library/<id>/`), niciodată din UI;
  - folosește același `JobManager` și același flux SSE, deci progresul se vede ca la import;
  - la final, dacă `analysis/guitar_presence.json` lipsește (melodii vechi), se generează la `build_song` (pasul deja există; se verifică pe o melodie veche simulată);
  - buton „Reprocess” în fiecare rând din „Melodiile mele”, cu modal mic de opțiuni (acordaj, sursă) și confirmare.
- **Teste:** backend: 404/409/200 + corpul validat; frontend: butonul trimite opțiunile și deschide progresul.
- **Poarta:** pytest + vitest verzi; verificat real: o melodie din cache se reface cu `guitar+other` și produce `song.json` valid, fără re-separare (durata totală mică).
- **În afara pasului:** ștergerea/redenumirea, reimportul din fișier.

#### Pasul 49: Auto-scroll complet
- **Executant:** Haiku.
- **Obiectiv:** auto-scroll-ul nu se mai blochează greșit, iar utilizatorul are control complet din tastatură.
- **Creează/modifică:** `frontend/src/sync/autoScroll.ts`, `frontend/src/components/TabArea.tsx`, `frontend/src/components/HelpModal.tsx`, `frontend/src/lib/transportKeys.ts`, `frontend/src/i18n/en.ts`, testele lor.
- **Context de citit:** `frontend/src/sync/autoScroll.ts`, `frontend/src/lib/transportKeys.ts`, `frontend/src/components/HelpModal.tsx`, §4.7 (regula auto-scroll).
- **Specificație:**
  - suspendarea auto-scroll-ului se face și la bara de scroll trasă și la tastele de navigare (PageUp/PageDown, Home/End, săgeți cu Shift), cu aceeași fereastră de 3 s;
  - scurtăturile noi sunt listate în Ajutor (Space, `[`, `]`, săgeți de seek, Escape);
  - fără cod mort: regulile existente de wheel/touch rămân.
- **Teste:** unitare pentru detectarea motivului de suspendare și pentru lista de scurtături.
- **Poarta:** vitest, typecheck, lint; verificat real în browser: tras bara de scroll suspendă 3 s, apoi auto-scroll revine; PageDown face același lucru.

#### Pasul 50: Progres real în transcriere
- **Executant:** Haiku.
- **Obiectiv:** bara de progres se mișcă în timpul transcrierii, nu stă pe loc.
- **Creează/modifică:** `backend/tabstudio/transcription.py` (bucăți cu suprapunere + callback), `backend/tabstudio/pipeline.py` (legarea callback-ului la `emit`), `frontend/src/i18n/en.ts` (mesajul „This can take a few minutes”), testele lor.
- **Context de citit:** `backend/tabstudio/transcription.py`, `backend/tabstudio/pipeline.py` (doar etapa `transcribe_raw`), §4.3 (ponderile de progres), §4.5.
- **Specificație:**
  - transcrierea rulează pe bucăți (ex. 20 s cu 1 s suprapunere), notele de la margini se dedup, iar după fiecare bucată se apelează un `progress(fraction)`; fracția intră în cele 15% ale etapei `transcribe_raw`;
  - fără schimbarea formatului `notes_raw.json`; `STAGE_VERSION` crește;
  - UI: textul modalului de progres spune explicit că poate dura câteva minute (apare pentru import și reprocess).
- **Teste:** cu un predictor fals pe bucăți se verifică fracțiile monotone 0→1 și dedup-ul de suprapunere; pe fixture-ul slow, numărul de note rămâne în aceeași marjă.
- **Poarta:** pytest (inclusiv slow) + vitest; progresul ajunge la 1,0; pe un fragment real de 20 s se vede mișcarea în UI.

---

### Faza H: Fiabilitate (51–53)

#### Pasul 51: Job Object și lock unic
- **Executant:** Haiku; orchestratorul verifică pe Windows (dacă nu e disponibil, testul se sare justificat).
- **Obiectiv:** anularea ucide tot arborele worker-ului, iar importul și ștergerea nu mai pot concura.
- **Creează/modifică:** `backend/tabstudio/jobs.py`, `backend/tabstudio/library.py` (doar lock-ul), `backend/tabstudio/server.py` (doar `DELETE` și `POST /api/import`), testele lor.
- **Context de citit:** `backend/tabstudio/jobs.py`, `backend/tabstudio/library.py` (doar `_LOCK` și `delete`), `backend/tabstudio/server.py` (doar `DELETE /api/songs/{id}` și `POST /api/import`).
- **Specificație:**
  - pe Windows, worker-ul se pornește într-un Job Object cu `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`; anularea închide handle-ul și ucide tot arborele, inclusiv nepoții; pe celelalte sisteme rămâne comportamentul actual (proces group);
  - un singur lock (același obiect) acoperă `is_busy()` + pornirea jobului + `DELETE`, astfel încât un `DELETE` în timpul importului să dea 409, nu să corupă;
  - fără ctypes în codul portabil (izolat într-un modul/funcție cu `sys.platform`).
- **Teste:** pe Windows: un worker fals care pornește un nepot și apoi e anulat → niciun proces rămas; concurență `DELETE` + import → 409; pe macOS/Linux testele specifice Windows sunt marcate `skipif` justificat.
- **Poarta:** pytest verde; testul de concurență rulează de 20 de ori fără eșec; pe Windows (dacă există mașină) verificarea reală a nepoților.

#### Pasul 52: Header-e pe 400, stare de redare durabilă
- **Executant:** Haiku.
- **Obiectiv:** niciun răspuns nu pleacă fără header-ele de securitate; poziția și viteza supraviețuiesc și ștergerii `library.db`.
- **Creează/modifică:** `backend/tabstudio/server.py`, `backend/tabstudio/library.py`, `backend/tests/test_server.py`, `backend/tests/test_library.py`.
- **Context de citit:** `backend/tabstudio/server.py` (middleware-ul și `start_server`), `backend/tabstudio/library.py` (`rebuild_index`, `update`), §4.6 (secțiunea Securitate).
- **Specificație:**
  - răspunsurile 400 generate de uvicorn înainte de middleware (Host invalid, request line prost) primesc COOP/COEP/CORP/nosniff — printr-un `Server`/protocol wrapper la nivel de socket sau prin filtru de răspuns documentat în ADR-0005;
  - `last_position_sec`/`last_speed` se scriu și într-un fișier mic per melodie (ex. `playback.json` în folderul melodiei, scriere atomică), citit la `rebuild_index` și la `register`; `library.db` rămâne cache-ul rapid;
  - contractul `PATCH`/`GET /api/songs` nu se schimbă.
- **Teste:** un request cu Host invalid primește header-ele; după ștergerea `library.db` și `rebuild_index`, poziția și viteza sunt aceleași; fișier corupt → valorile implicite.
- **Poarta:** pytest verde; verificat real pe serverul pornit: `curl` cu Host greșit arată header-ele; ștergerea `library.db` + rebuild păstrează poziția.

#### Pasul 53: Config pytest și PyInstaller fixat
- **Executant:** Haiku.
- **Obiectiv:** comenzile din orice folder se comportă la fel, fără avertismente; build-ul e reproductibil din lockfile.
- **Creează/modifică:** `backend/pyproject.toml` (grupul `packaging` și `[tool.pytest.ini_options]`), `pytest.ini` sau `pyproject.toml` din rădăcină (dacă e nevoie), `scripts/build.ps1`, `backend/uv.lock`.
- **Context de citit:** `backend/pyproject.toml`, `scripts/build.ps1`, §0.2 (verificarea de pornire).
- **Specificație:** `pytest` din rădăcină și din `backend/` găsește aceeași colecție și nu mai dă `PytestUnknownMarkWarning`; PyInstaller intră pinuit (`==6.22.3`) într-un grup `packaging` din `pyproject.toml`, iar `build.ps1` îl ia din grup (nu din `uv run --with`).
- **Teste:** `pytest -q --collect-only` din rădăcină și din `backend/` → același număr de teste, zero avertismente de marker.
- **Poarta:** ambele comenzi curate; `uv lock --check` OK; `build.ps1` conține versiunea pinuită.

---

### Faza I: Documentație (54)

#### Pasul 54: Sincronizarea planului cu realitatea
- **Executant:** Haiku (texte) + orchestratorul (verdict).
- **Obiectiv:** `plan.md` §4 să descrie codul care există, iar „Probleme cunoscute” din `progress.md` să conțină doar ce mai e adevărat.
- **Creează/modifică:** `plan.md` (§4.1, §4.6, §4.7), `progress.md`.
- **Context de citit:** `plan.md` §4, `progress.md` (doar „Probleme cunoscute”), `backend/tabstudio/server.py` (doar rutele și middleware-ul).
- **Specificație:**
  - §4.6: `/api/diagnostics`, Range pe `/media`, `Host localhost:<port>`, endpoint-ul de reprocess din Pasul 48, `GET /api/guitar-presence` dacă există;
  - sursa de transcriere `mix` e în §4.3 (deja adăugată) și se verifică formularea;
  - §4.1 primește fișierele lipsă: `docs/07-macbook-ro.md`, `tests/support/guitarset.py`, `tests/support/processes.py`, `scripts/evaluate_guitarset.py`, `guitar_presence.py`, `bass_track.py`, `settings.py`;
  - linia 12 („Starea la auditul din 2026-12-12”) e depășită: se rescrie ca o propoziție despre starea curentă, iar istoricul rămâne în `progress.md`;
  - linia din §1 care spune 3–20 de minute se verifică pe cifrele măsurate;
  - licența repo-ului: MIT, confirmat de utilizator;
  - „Probleme cunoscute” din `progress.md`: se șterg intrările închise (marker `slow`, `torch_cpu.dll`, PyInstaller, header-ele 400, Job Object, stare de redare) și rămân doar cele reale;
  - **NU** se atinge captura `TODO-SCREENSHOT` din README: se cere poza utilizatorului.
- **Poarta:** fiecare afirmație din §4 e verificabilă cu o comandă sau un fișier existent; `progress.md` sub ~300 de rânduri; diferența față de cod e zero pe rutele API.

---

## 6. Backlog după MVP (nu se lucrează fără o decizie explicită)

- Buclă A–B pe măsuri.
- Redenumire din listă.
- Reluare de unde ai rămas.
- Căutare avansată.
- Detecție palm mute (P.M.).
- Editor simplu de TAB: click pe notă → altă coardă sau alt fret.
- Notație ritmică avansată: triolete, swing, legato peste bară, schimbări de măsură.
- Interfață în română.
- Audio ținut ca Int16 în worklet, ca să scadă memoria la jumătate.
- GitHub Actions care construiește installer-ul la fiecare release.
- Semnare digitală a codului.
- Actualizare automată.
- Evaluarea unor modele de transcriere mai grele (de exemplu YourMT3+).
- Accelerare GPU (DirectML). E un proiect separat: exportul htdemucs în ONNX e dificil.

---

## 7. Riscuri urmărite

| Risc | Unde se verifică | Plan de rezervă |
|---|---|---|
| ~~Versiuni incompatibile (demucs, torchaudio, numpy, basic-pitch)~~ **Închis** la Pasul 1: combinația e fixată și reproductibilă (ADR-0001) | Pasul 1 | La fiecare modificare de versiune se rulează din nou `check_env.py` și se actualizează ADR-0001. |
| ~~libsndfile nu decodează MP3~~ **Închis** la Pasul 1: libsndfile 1.2.2 scrie și citește MP3, fără FFmpeg (ADR-0001) | Pasul 1 | — |
| ~~PyInstaller + torch/librosa/numba~~ **Închis** la Spike A: `--onedir` funcționează offline în Windows Sandbox, Planul B nu e necesar (ADR-0002) | Spike A (Pasul 4) | — |
| ~~Stretcher slab la 0.5x, sau derivă~~ **Închis** la Spike B: Signalsmith, derivă −0,01 ms/min la 0.5x (ADR-0003, ADR-0004). Rămâne de evaluat calitatea pe chitară reală distorsionată | Spike B (Pasul 5), calitatea la Pasul 22 | SoundTouch nu e o alternativă bună pentru sincronizare (±14 ms std la 0.5x, ADR-0003). Viteze pre-randate în backend. |
| ~~Cursorul alphaTab nu se poate controla~~ **Închis** la Spike B: cursor propriu pe `beat.absolutePlaybackStart` (ADR-0004) | Spike B | — |
| Calitate slabă a transcrierii pe chitară distorsionată. **Mai grav decât părea:** stem-ul `guitar` al fixture-ului sintetic e aproape mut în Demucs (energia merge pe `bass`), deci niciun scor sintetic nu validează separarea (ADR-0002) | Pasul 22, cu audio real | `--guitar-source guitar+other`, ajustarea curățării, export `.gp` pentru corectare manuală. |
| **Nou:** Basic Pitch lent: 9,5–22,2 s pe 10 s de audio, cea mai lungă etapă pe un clip scurt (ADR-0002) | Pasul 11 (profilare) | Se măsoară pe o melodie întreagă; se analizează `predict()` pe ferestre; se acceptă dacă rămâne în 3–20 de minute pe melodie (§1). |
| **Nou:** dimensiunea `dist` ≈ 1,3 GB și installer mare; `torch_cpu.dll` (295 MB) apare de două ori (ADR-0002) | Pașii 37–38 | Deduplicare; excluderi suplimentare în spec; măsurare după LZMA2. |
| **Nou:** `vcruntime140_threads.dll` lipsește pe un Windows curat și blochează pornirea (ADR-0002) | Pașii 37–39 (Sandbox) | Inclusă în bundle/installer sau VC++ redistributable. |
| **Nou:** worklet-ul cere `new Function` și compilare WASM; un CSP restrictiv sau o resursă de pe alt origin (COEP `require-corp`) strică redarea (ADR-0003, ADR-0005) | Pașii 23, 25, 28 | CSP cu `'unsafe-eval'` / `'wasm-unsafe-eval'` doar pentru origin-ul aplicației; toate resursele pe același server. |
| **Nou:** comportamentul în pywebview/WebView2 netestat: spike-ul a rulat într-un pane Chromium și în browserul utilizatorului (ADR-0005) | Pasul 25, apoi 32 | Verificare manuală a `crossOriginIsolated` și a worklet-ului în WebView2; dacă nu funcționează, se evaluează alt mod de încărcare. |
| **Nou:** ceasul are un pas minuscul înapoi (~20 ms) la reluarea după pauză; după seek, primele ~60 ms sunt un fade-in (ADR-0004) | Pașii 28, 32 | Ignorarea rapoartelor mai vechi decât ultimul `play`. |
| **Nou:** `beat_map` real trebuie să înceapă la prima bătaie a măsurii 0 și să acopere ultima măsură, altfel cursorul se decalează (ADR-0004) | Pașii 13, 14, 29 | Test care verifică alinierea indexului pătrimii cu partitura. |
| Memorie (decodarea pistelor în WebView, worker-ul AI). Vârful măsurat al worker-ului pe 10 s: 1,16–1,26 GB (ADR-0002); minimul declarat e 8 GB | Pașii 10, 32 | Limită de 10 minute per melodie. Int16 în worklet (backlog). |
| Antivirus / SmartScreen | Pasul 39 | Notă în README. Bootloader PyInstaller compilat local. Semnare (backlog). |
| WebView2 lipsă (Windows 10 / LTSC) | Pasul 38 | Installer-ul standalone inclus. |
