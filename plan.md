# TabStudio — plan.md

> Documentul de referință al proiectului. Orchestratorul îl citește la începutul fiecărei sesiuni, împreună cu `progress.md`, și **nu scanează restul codului**.
> Planul se schimbă doar cu acordul utilizatorului. Progresul nu se scrie aici, ci în `progress.md`.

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

**Cerințe minime:** Windows 10/11 x64, 8 GB RAM, ~3 GB spațiu liber. AI-ul rulează pe CPU. O melodie de 4 minute se procesează o singură dată, în 3–20 de minute în funcție de PC, apoi rămâne în cache.

**Calculatorul de dezvoltare:** Python 3.11, Node 22, Git, Ryzen 5 3600, AMD RX 6600 XT (fără CUDA).

**Așteptare realistă:** TAB-ul generat e o **ciornă bună**, nu un TAB oficial. Calitatea se măsoară (Pasul 22), iar exportul `.gp` (Pasul 36) permite corectarea în TuxGuitar sau MuseScore.

---

## 2. Decizii fixe

| Domeniu | Decizie | Motiv |
|---|---|---|
| Mediu Python | Python 3.11 + **uv** + `uv.lock` | Build reproductibil și conflicte de versiuni vizibile imediat. |
| Separare | Demucs `htdemucs_6s`, apelat direct prin `get_model` + `apply_model` (fără CLI-ul demucs, fără citire audio prin torchaudio) | Are pistă de chitară dedicată. Evităm partea de I/O din torchaudio, aflată în curs de abandonare. |
| Transcriere | Basic Pitch, **doar backend ONNX** (fără TensorFlow) | TensorFlow ar adăuga ~1 GB la build și e greu de împachetat. |
| Ritm | beat_this, postprocesare `minimal` (fără madmom, fără DBN), checkpoint local | madmom e greu de instalat și de împachetat. |
| Citire/scriere audio | `soundfile` (libsndfile: mp3/wav/flac/ogg) + `soxr` pentru reeșantionare. **Fără FFmpeg.** | Scăpăm de un binar de ~100 MB și de întrebarea de licență GPL. Se confirmă la Pasul 1. |
| Format pe disc | FLAC 24-bit, 44.1 kHz, stereo | Fără pierderi, fără întârziere de encoder, aceleași eșantioane pentru analiză și pentru player. |
| Modele AI | Descărcate la **build** de `scripts/fetch_models.py` (cu verificare sha256) în `models/`. Nu stau în git. La rulare se încarcă doar de pe cale locală. | Instalare și rulare complet offline. |
| Procese | UI (`TabStudio.exe`) + worker (`tabstudio-worker.exe`, același CLI). Procesul UI **nu importă torch**. | UI pornește repede și rămâne fluid. Anularea înseamnă oprirea worker-ului. Un crash în AI nu dărâmă interfața. |
| Punte Python ↔ UI | Server HTTP local (Starlette + uvicorn) pe `127.0.0.1`, port aleator, token. pywebview doar deschide fereastra. | Audio-ul nu trece prin puntea JSON. Interfața se poate dezvolta și în Chrome. Header-ele COOP/COEP sunt posibile. |
| Frontend | Vite + React + TypeScript strict. Fără biblioteci UI. | Rapid și ușor. |
| Randare TAB | alphaTab, versiune fixată la Spike B, cu **player-ul alphaTab dezactivat** | Ceasul audio e al nostru. |
| Sincronizare | Un singur ceas: poziția din sursă raportată de AudioWorklet. **Harta de bătăi** e sursa de adevăr. Cursorul e calculat de noi. | Elimină deriva dintre ceasuri. |
| Viteză | Un singur AudioWorklet: mixează pistele, apoi trece suma printr-**un singur** stretcher. Viteze discrete 0.5 / 0.75 / 1.0. Stretcher-ul (Signalsmith Stretch vs SoundTouch) se alege la Spike B. | Pistele rămân aliniate la eșantion. Costul de procesor e cel al unei singure piste. |
| Mixer | guitar, vocals, bass, drums, rest (pian + other), click (metronom, implicit pe mute) | Pista de pian din 6s e slabă, deci intră în „rest”. |
| Bibliotecă | SQLite = index care se poate reconstrui din folderele melodiilor (song.json e sursa de adevăr). | O singură sursă de adevăr. |
| Împachetare | PyInstaller `--onedir`, 2 exe care împart bibliotecile (Planul B: Python portabil; decizia vine la Spike A) + Inno Setup **per utilizator** (fără admin) | `--onefile` ar extrage 1,5 GB la fiecare pornire. Instalarea fără admin e mai simplă pentru prieten. |
| Limba interfeței | Engleză în MVP, textele centralizate în `src/i18n/en.ts` (româna e în backlog) | Portofoliu. Decizie deschisă: utilizatorul o poate schimba. |
| Licența repo-ului | MIT (de confirmat de utilizator) | — |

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
  backend/
    pyproject.toml  uv.lock
    tabstudio/
      __init__.py  __main__.py  cli.py  paths.py  models.py
      song_model.py  audio_io.py  stages.py
      separation.py  transcription.py  cleanup.py  beats.py
      quantize.py  fretboard.py  click.py  alphatex.py  ascii_tab.py
      pipeline.py  library.py  server.py  jobs.py  app.py
    tests/
      support/synth.py      (generator audio sintetic, Pasul 3)
      golden/               (fișiere de referință pentru teste)
      test_*.py
  frontend/                 (din Pasul 26)
  models/                   (în .gitignore, umplut de scripts/fetch_models.py)
  scripts/  check_env.py  fetch_models.py  make_sync_fixture.py  evaluate.py  build.ps1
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
    analysis\other.flac       (pentru --guitar-source guitar+other)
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
| `transcribe_raw` | scumpă | stems | `analysis/notes_raw.json` | guitar_source, pragurile Basic Pitch |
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

Comanda: `tabstudio process <fișier> --json-progress [--tuning standard|eb|dropd] [--guitar-source guitar|guitar+other] [--beat-source mix|drums] [--title T] [--artist A]`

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
- header-ul `Host` trebuie să fie `127.0.0.1:<port>`;
- toate răspunsurile poartă `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp` și `Cross-Origin-Resource-Policy: same-origin`.

| Metodă | Cale | Corp / Răspuns |
|---|---|---|
| GET | `/api/health` | `{ok, version}` |
| GET | `/api/songs?q=` | `[{id,title,artist,duration_sec,created_at,tuning,last_position_sec,last_speed}]` |
| GET | `/api/songs/{id}` | song.json |
| PATCH | `/api/songs/{id}` | `{title?, artist?, last_position_sec?, last_speed?}` |
| DELETE | `/api/songs/{id}` | 204 |
| POST | `/api/dialog/open-audio` | `{path: string \| null}` (dialog nativ pywebview) |
| POST | `/api/import` | `{path, tuning, guitar_source, title?, artist?}` → `{job_id}`; 409 dacă rulează deja un job |
| GET | `/api/jobs/{job_id}/events` | SSE: mesajele din §4.5, plus `{"type":"cancelled"}` |
| POST | `/api/jobs/{job_id}/cancel` | 204 |
| GET/PUT | `/api/settings` | `{latency_offset_ms, default_tuning}` |
| POST | `/api/export` | corp binar + `?name=` → dialog „Save as” → `{saved_path \| null}` |
| GET | `/media/{id}/{rel_path}` | doar fișiere din folderul melodiei, cu extensia `.flac`, `.alphatex` sau `.json` |

### 4.7 Motorul audio și sincronizarea

**Motorul audio:**
- `AudioContext({sampleRate: 44100, latencyHint: "interactive"})`, cu `resume()` la primul Play.
- La încărcare: `fetch` → `decodeAudioData` → `Float32Array` pe fiecare canal → transfer spre worklet. Toate pistele au aceeași lungime (cele mai scurte se completează cu zero).
- Worklet-ul ține: `srcPos` (în frame-uri sursă), `playing`, `speed`, `gains[]`. Pe fiecare bloc audio: Σ(pistă × câștig) → stretcher → ieșire.
- Worklet-ul raportează `{srcPosAudible, contextTime}` la ~20 ms, unde `srcPosAudible = srcPosConsumat − latențaStretcher` (în frame-uri sursă). **Formula exactă se fixează în Spike B.**
- Ceasul pe firul principal: `songTime = srcPosAudible/44100 + (acum − contextTime)·speed − (outputLatency + baseLatency)·speed + latency_offset_ms/1000`.
- **Reguli pentru câștig:** dacă există cel puțin un Solo, câștigul efectiv e `vol` pentru pistele pe Solo și 0 pentru celelalte. Altfel, câștigul e 0 pentru pistele pe Mute și `vol` pentru restul. Pista click pornește pe Mute.
- **Seek:** mesaj spre worklet care resetează starea stretcher-ului.

**Cursorul** (funcții pure în `frontend/src/sync/`, testate cu vitest):
- `timeToTick(beatMap, t)`:
  - indexul fracționar de pătrime: `q = i + (t − beats[i].t)/(beats[i+1].t − beats[i].t)`, limitat la capete;
  - `tick = q · 960` (alphaTab folosește 960 de tick-uri pe pătrime).
- `tickToTime(beatMap, tick)`: inversa, folosită pentru click pe TAB → seek.
- `tickToCursor(beatBounds, tick)`:
  - caută beat-urile alphaTab vecine după tick și interpolează `x`;
  - dacă beat-ul următor e pe alt rând, interpolează până la capătul barei.
- `beatBounds` se construiește după randare din `boundsLookup`. Sursa tick-ului se fixează în Spike B, de exemplu `beat.absolutePlaybackStart`.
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
- **Executant:** Haiku.
- **Context de citit:** §4.4, ADR-0004, `spikes/sync/public/fixture/song.alphatex`.
- **Specificație:** `to_alphatex(song) -> str`, folosind **doar** subsetul fixat în Spike B. Antetul conține titlul, artistul, tempo-ul median și acordajul. Fiecare eveniment produce exact un beat.
- **Teste:**
  - fișier de referință (golden);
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
- **Praguri inițiale** (le confirmă utilizatorul după prima măsurătoare):
  - fixture curat: F1 pe note ≥ 0.9;
  - fixture distorsionat: F1 pe note ≥ 0.7;
  - beat F ≥ 0.9.
- **Poarta:**
  - `evaluation.md` conține tabelul cu valorile de referință (baseline);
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
  - încarcă `/media/<id>/song.alphatex`;
  - după randare, construiește `beatBounds`;
  - verifică invariantul „numărul de beat-uri alphaTab = numărul de evenimente”; dacă nu se respectă, afișează o eroare vizibilă.
- **Teste:** `buildBeatBounds` pe date simulate.

#### Pasul 28: Motorul audio
- **Executant:** Sonnet (port din Spike B).
- **Context de citit:** §4.7, ADR-0003, ADR-0004, `spikes/sync/src/*`.
- **Specificație:** `audio/engine.ts` + `audio/engine.worklet.ts` cu metodele `load(stems)`, `play()`, `pause()`, `seek(sec)`, `setSpeed(s)`, `setTrack(name, {vol, mute, solo})` și evenimentul `onClock`.
- **Teste:** regulile Mute/Solo și estimatorul de ceas (funcții pure).

#### Pasul 29: Cursorul și auto-scroll-ul
- **Executant:** Sonnet (port din Spike B).
- **Specificație:** §4.7. Bucla requestAnimationFrame, auto-scroll-ul cu suspendare la scroll manual, click pe beat → seek.
- **Teste:** funcțiile din `sync/`, copiate împreună cu testele lor din Spike B.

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
  - `packaging/tabstudio.spec` cu două exe-uri (`TabStudio.exe` fără consolă, `tabstudio-worker.exe` cu consolă) care împart același `COLLECT`, plus `frontend/dist` și `models/`. Sau varianta Planului B, dacă așa a decis ADR-0002;
  - `scripts/build.ps1`: `npm ci` → `npm run build` → `uv sync` → `fetch_models` (verificarea sha) → PyInstaller.
- **Poarta:** `dist` rulează local de la cap la coadă; dimensiunea e notată.

#### Pasul 38: Installer-ul
- **Executant:** Sonnet.
- **Specificație:** `packaging/installer.iss`:
  - `PrivilegesRequired=lowest`, instalare în `{localappdata}\Programs\TabStudio`;
  - iconiță pe Desktop (bifată implicit), intrare în meniul Start, dezinstalare;
  - verifică WebView2 în registry și, dacă lipsește, rulează installer-ul standalone inclus;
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
| Versiuni incompatibile (demucs, torchaudio, numpy, basic-pitch) | Pasul 1 | Fixare pe versiuni mai vechi. Fork demucs (codul are licență MIT). |
| libsndfile nu decodează MP3 | Pasul 1 | FFmpeg revine în plan (build LGPL). |
| PyInstaller + torch/librosa/numba | Spike A (Pasul 4) | Planul B: Python portabil. |
| Stretcher slab la 0.5x, sau derivă | Spike B (Pasul 5) | Celălalt stretcher. Viteze pre-randate în backend. |
| Cursorul alphaTab nu se poate controla | Spike B | syncPoints din alphaTab ≥ 1.5. |
| Calitate slabă a transcrierii pe chitară distorsionată | Pasul 22 | `--guitar-source guitar+other`, ajustarea curățării, export `.gp` pentru corectare manuală. |
| Memorie (decodarea pistelor în WebView, worker-ul AI) | Pașii 5, 32 | Limită de 10 minute per melodie. Int16 în worklet (backlog). |
| Antivirus / SmartScreen | Pasul 39 | Notă în README. Bootloader PyInstaller compilat local. Semnare (backlog). |
| WebView2 lipsă (Windows 10 / LTSC) | Pasul 38 | Installer-ul standalone inclus. |
