> Traducere din versiunea în engleză (04-deep-dive-en.md). Dacă diferă, versiunea în engleză are prioritate.

# Analiză detaliată TabStudio

O prezentare tehnică a TabStudio, pentru cititorii care vor să înțeleagă designul, compromisurile și
lacunele cunoscute. Deciziile cu impact pe termen lung sunt înregistrate ca ADR-uri în
[docs/adr](adr/README.md); acest document trimite la ele acolo unde e relevant. Măsurătorile provin din
[docs/evaluation.md](evaluation.md) și din ADR-uri. Acolo unde o cifră este sintetică, pe audio real sau
încă nemăsurată, textul o spune explicit.

## 1. Arhitectura proceselor

TabStudio rulează ca două procese:

- **`TabStudio.exe`**, procesul de interfață. Pornește un server HTTP local și deschide o fereastră
  pywebview (WebView2). Nu importă torch, deci pornește rapid și rămâne receptiv.
- **`tabstudio-worker.exe`**, procesul AI, construit din aceeași CLI. Interfața îl pornește ca subproces
  pentru fiecare import. Rulează pipeline-ul și scrie progresul ca linii JSON pe stdout.

Consecințe:

- Un crash într-un model nu închide fereastra; interfața raportează eroarea venită din worker.
- Anularea unui import oprește arborele de procese al worker-ului (`taskkill /T /F`). Cache-ul etapelor
  terminate rămâne.
- Rulează un singur import odată (o a doua cerere primește HTTP 409).

Jurnalele pentru oameni merg la stderr și la `logs\app.log` sau `logs\worker-<song_id>.log`. Stdout
transportă doar linii de protocol. Basic Pitch scrie singur pe stdout, deci worker-ul redirecționează
ieșirea `print` către stderr în timpul pipeline-ului (descoperit într-o rulare reală a subprocesului, nu în
testele cu mock-uri).

## 2. Serverul HTTP local (ADR-0005)

Interfața este servită de Starlette sub uvicorn, pe `127.0.0.1`, cu un port atribuit de sistemul de
operare. Nu este un pod JavaScript: fișierele audio sunt cerute prin HTTP de pagină, deci același server
poate fi folosit și dintr-un browser obișnuit, în timpul dezvoltării.

Măsuri de securitate:

- **Doar loopback.** Socket-ul se leagă la `127.0.0.1:0`.
- **Token.** La pornire se generează un token aleator de 32 de octeți. `/api/*` și `/media/*` îl cer în
  antetul `X-TabStudio-Token`, sau ca `?t=` pentru EventSource și URL-urile media (comparat cu
  `secrets.compare_digest`). Resursele statice nu au nevoie de el.
- **Verificarea Host.** Cererile trebuie să conțină `Host: 127.0.0.1:<port>` sau `localhost:<port>`,
  altfel primesc 403. Planul permitea doar `127.0.0.1`; forma `localhost` a fost adăugată (documentată
  în progress.md).
- **Antete de izolare la fiecare răspuns**, inclusiv pentru 401, 403, 404, 405, 416 și 500:
  `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`,
  `Cross-Origin-Resource-Policy: same-origin`, plus `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer` și `Cache-Control: no-store` pe `/api`. Aceste antete fac
  `crossOriginIsolated` adevărat, lucru de care au nevoie audio worklet-ul și WASM (ADR-0003, ADR-0005).
- **Fără CORS.** Cererile cross-origin nu sunt permise; `OPTIONS` returnează 405.
- **Lacună cunoscută:** răspunsurile 400 generate de uvicorn înainte să ruleze middleware-ul nu au aceste
  antete. Este înregistrată în progress.md ca limitare cunoscută.

**Media sigură.** `GET /media/<song_id>/<relpath>` servește doar fișiere `.flac`, `.json` și `.alphatex`
din folderul melodiei. Validarea este pe straturi: verificări ale segmentelor (fără `..`, fără segmente
goale sau punct, nume rezervate Windows, NTFS alternate data streams), apoi `resolve()` cu verificarea
apartenenței la folder, apoi refuzul symlink-urilor și al junction-urilor. Căile respinse primesc 404.
`Range` este suportat prin `FileResponse` (planul spunea că nu e necesar; a fost adăugat). Oricine deține
tokenul poate citi `song.json`; este intenționat, deoarece acolo nu se stochează secrete.

Testare: aproximativ 90 de variante de traversare, abuzuri de Host și token, verificări de bind și antete
Range abuzive au fost rulate împotriva serverului live, fără ocolire găsită (progress.md, pasul 23).

**Alte endpoint-uri cu reguli de securitate:**

- `POST /api/import` primește un corp JSON limitat la 64 KiB (413 peste această limită) și o cale absolută
  către un fișier local existent. Căile UNC, `\\?\` și `\\.\` sunt respinse.
- `POST /api/export?name=` ia calea țintă doar din dialogul nativ Save As. Numele este curățat, extensia
  este limitată la `.gp`, `.gp5` sau `.txt`, ieșirea este limitată la 16 MiB și este scrisă atomic, prin
  `mkstemp`.

**Lista endpoint-urilor:** `/api/health`, `/api/songs` (GET, PATCH, DELETE), `/api/songs/{id}`,
`/api/import`, `/api/jobs/{id}/events` (SSE, cu replay pentru abonații târzii), `/api/jobs/{id}/cancel`,
`/api/settings` (GET, PUT), `/api/dialog/open-audio`, `/api/export`, `/api/diagnostics` și `/media/...`.

## 3. Pipeline, cache-ul etapelor și scrierile atomice

Pipeline-ul are cinci etape: `decode`, `separate`, `transcribe_raw`, `beats` și `build_song`. Etapele
costisitoare sunt puse în cache; `build_song` este ieftin și rulează mereu. Ponderile progresului: decode
2%, separate 70%, transcribe 15%, beats 10%, build 3%.

**Chei.** Cheia unei etape este SHA-256 al unui JSON canonic care conține `{stage, STAGE_VERSION, params,
upstream_keys}`. Cheile se înlănțuie: schimbarea unei etape din amonte schimbă fiecare cheie din aval.
Cheia de decodare folosește hash-ul conținutului. `song_id` sunt primele 16 caractere hexadecimale din
SHA-256 al conținutului fișierului de intrare, deci același audio primește același id.

**Markere.** Fiecare etapă scrie `stages/<stage>.done.json` cu `{key, outputs, created_at}`. O etapă este
sărită doar dacă markerul există, cheia se potrivește și toate ieșirile există. Ieșirile sunt scrise ca
`*.tmp` și redenumite cu `os.replace`; markerul este scris ultimul, deci o rulare întreruptă nu pare
niciodată completă. `STAGE_VERSION` se incrementează când se schimbă algoritmul unei etape costisitoare.

**Comportament măsurat.** La o rerulare, sărirea prin cache durează sub 5 secunde pe fixture-ul de test.
Schimbarea acordajului rerulează doar `build_song`, cum a fost proiectat (progress.md, pasul 19).

**Protocolul worker-ului.** Un obiect JSON pe linie, pe stdout: mesaje `stage`, `progress`, `done` și
`error`. Coduri de ieșire: 0 succes, 1 eroare după o linie `error`, 2 argumente invalide, 130 la Ctrl+C.
Câmpul `log` al unui mesaj `error` poate fi `null` când fișierul de jurnal nu există încă; documentul de
protocol arată un șir de caractere. Interfața acceptă `null`.

**Notă despre pipe-urile Windows.** Un pipe stdout închis ridică `OSError` cu `EINVAL`, nu
`BrokenPipeError`, deci CLI-ul folosește o subclasă dedicată a `BaseException` ca să se oprească curat,
fără traceback.

## 4. Modelul melodiei (`song.json` v1)

`song.json` este sursa de adevăr; indexul SQLite poate fi reconstruit din el. Dataclass-urile sunt
imutabile (frozen), iar `song_model.validate()` impune aceste invariante (rezumat):

1. **Corzile** sunt numerotate de la 1 (cea mai subțire) la 6. Tablourile MIDI de acordaj: standard
   `[64,59,55,50,45,40]`, Eb `[63,58,54,49,44,39]`, Drop D `[64,59,55,50,45,38]`.
2. **Bătăile** sunt strict crescătoare în timp. Bătăile extrapolate la margini au `extrapolated: true` și
   pot fi în afara intervalului `[0, duration]`.
3. **Începutul măsurii:** măsura `m` acoperă bătăile `[m*beats_per_bar, (m+1)*beats_per_bar)`.
4. **Măsura** este `[4,4]` sau `[3,4]`, aceeași pentru toată melodia.
5. **Evenimentele** sunt sortate după `pos16`, contigue, fără suprapuneri, iar suma lor este
   `beats_per_bar * 4` șesisprezecimi. Duratele sunt în `{1,2,3,4,6,8,12,16}`. Lista `notes` goală
   înseamnă pauză.
6. **Fără legato peste măsuri** în MVP: o notă care ar trece linia de măsură este scurtată.
7. **Note:** cel mult o notă pe coardă per eveniment; `midi == tuning[string-1] + fret`;
   `0 <= fret <= 24`; `palm_mute` este mereu fals (rezervat).
8. **Legătura cu alphaTab:** fiecare eveniment devine exact o bătaie alphaTab, în aceeași ordine. O
   nepotrivire afișează o alertă în vizualizarea TAB în loc de un cursor nealiniat (vezi secțiunea 8).

Etapa care a introdus modelul a adăugat 37 de teste, iar 21 de mutații ale codului modelului au fost
prinse de ele (progress.md, pasul 7).

## 5. Transcriere, curățare și cuantizare

- **Transcriere:** Basic Pitch 0.4.0, doar prin modelul său ONNX (`nmp.onnx`, fără TensorFlow). Ieșirea
  brută pe fixture-ul curat: note F1 0.7879. Eroarea principală sunt „fantomele” de octavă.
- **Curățarea** elimină fantomele de octavă și alte artefacte. După curățare, fixture-ul curat ajunge la
  note F1 1.0000, iar riff-ul distorsionat la 0.7326 (prag 0.70). Vezi [evaluation.md](evaluation.md).
- **Cuantizarea** aliniază notele pe o grilă de șesisprezecimi derivată din harta bătăilor și creează
  pauze pentru goluri, producând evenimente care respectă invariantele de mai sus.

## 6. Digitația: o căutare Viterbi

Notele fiecărui eveniment trebuie atribuite corzilor și pragurilor. `fretboard.py` rulează o căutare
Viterbi peste secvența evenimentelor. Fiecare poziție candidată are un cost (`FretCost`), iar un bonus
`power_chord_bonus` favorizează formele comune de power chord. Căutarea minimizează costul total al
melodiei.

Măsurat pe fixture-urile sintetice (acuratețea corzii/pragului):

- Melodie cu o singură notă, curată: 1.0000, atât pentru pipeline-ul complet, cât și pentru notele
  perfecte.
- Riff de power chords distorsionat: 0.6562 pentru pipeline-ul complet și 0.7188 când primește note
  perfecte. Multe înălțimi au mai multe poziții valide, deci o parte din diferență ține de ambiguitatea
  adevărului de referință, nu de o eroare clară. Documentul de evaluare o spune explicit.

Un subset GuitarSet (CC BY 4.0) ar oferi o verificare independentă. Nu a fost descărcat, deoarece
utilizatorul nu a aprobat încă descărcarea.

## 7. Harta bătăilor și sursa de tick-uri alphaTab (ADR-0004)

Harta bătăilor este sursa de adevăr pentru timp. Provine de la `beat_this` (checkpoint `final0.ckpt`,
postprocesare `minimal`: fără madmom, fără DBN). Harta începe de la prima bătaie a măsurii 0 și merge
până la sfârșitul ultimei măsuri. Indexul bătăii `i` din hartă este egal cu indexul de pătrime `i` din
partitură. Este o invariantă de care depinde cursorul.

**Maparea.** `timeToTick` calculează un index fracționar de bătaie, prin interpolare liniară între bătăi,
apoi `tick = q * 960` (alphaTab folosește 960 de tick-uri pe pătrime). `tickToTime` este inversul,
folosit pentru click-to-seek.

**Sursa de tick-uri.** Limitele bătăilor alphaTab folosesc `beat.absolutePlaybackStart` pentru valorile
de tick, nu `syncPoints`. Playerul propriu al alphaTab este dezactivat, pentru că ar vrea să-și
controleze ceasul. Cursorul caută bătăile vecine după tick și interpolează `x`.

**De ce nu o bătaie pentru o bătaie.** Harta bătăilor și bătăile alphaTab nu se potrivesc unu la unu:
fixture-ul are 344 de bătăi de pătrime și 667 de bătăi alphaTab după layout, deoarece optimile de la
finalul măsurilor sunt mai scurte. De aceea căutarea se face după tick.

**Tempo în antet.** Linia `\tempo` din antetul alphaTex este informativă. Timpul real vine din harta
bătăilor.

**Verificare.** Pe vizualizarea TAB reală, invariantul (numărul de bătăi alphaTab egal cu numărul de
evenimente) este verificat la fiecare randare. Fixture-ul a produs 667 de bătăi și 667 de evenimente; o
nepotrivire (644 vs 667, într-un test) afișează o alertă.

## 8. Motorul audio și ceasul (ADR-0003, ADR-0004)

**Graful motorului.** Un singur `AudioContext` la 44.1 kHz, cu `latencyHint: "interactive"`. Stemurile
sunt decodate cu `decodeAudioData`, iar toate pistele sunt copiate într-un singur AudioWorklet. Pe fiecare
bloc, worklet-ul calculează `sum(track * gain)` și o trimite printr-o **singură** instanță Signalsmith
Stretch. Un singur stretcher menține pistele aliniate la nivel de eșantion și costă cât o singură pistă.
La exact 1.0x, stretcher-ul este ocolit, deci ieșirea este o copie exactă a intrării.

**Câștiguri (gain).** Dacă cel puțin o pistă are solo, pistele cu solo folosesc volumul lor, iar toate
celelalte folosesc 0. În caz contrar, pistele oprite folosesc 0, iar restul folosesc volumul lor. Pista
click pornește oprită.

**Viteza și stretcher-ul.** Vitezele sunt 0.5, 0.75 și 1.0. Stretcher-ul primește fiecare bloc ca fereastră
`[end - bufLen, end)`, cu `end = round(srcPos) + inputLatency` (seek, apoi procesare). Presetul implicit
este un bloc de 120 ms (60 ms latență de intrare și 60 ms latență de ieșire). Presetul `cheaper` nu a
fost folosit.

**De ce Signalsmith și nu SoundTouch.** Spike-ul i-a comparat pe fixture-ul sintetic. Eroarea de poziție a
Signalsmith după calibrare a fost de 0.03 ms medie și 0.33 ms abatere standard la 0.5x; cea a SoundTouch a
fost de -0.8 ms medie și 14.2 ms abatere standard, cu jitter din designul său WSOLA în flux (ADR-0003).
Consumul de CPU al întregului worklet la 0.5x a fost de 6.7% dintr-un nucleu pentru Signalsmith și 7.3%
pentru SoundTouch; la 1x, prin stretcher, 5.8% față de 14%. Aceste cifre din spike sunt pe chitara
sintetică, nu pe muzică reală.

**Poziția raportată.** Worklet-ul postează `{srcPosAudible, contextTime, speed, playing}` la fiecare 7
blocuri de randare (aproximativ 20 ms). `srcPosAudible` este cadrul sursei efectiv audibil:

- la 1.0x: `srcPosAudible = srcPos`;
- cu Signalsmith: `srcPosAudible = srcPos - speed * 2680`, deoarece ieșirea întârzie cu o constantă de
  ~60.8 ms de timp de ieșire la orice viteză (2680 de cadre la 44.1 kHz).

**Ceasul din firul principal.**
`songTime = srcPosAudible/44100 + (now - contextTime - (outputLatency + baseLatency)) * speed + offset`.
`now` este `AudioContext.currentTime` interpolat cu `performance.now()` între cuantele de randare, limitat
la 50 ms (`ContextTimeSmoother`). Decalajul de latență al utilizatorului (-150 până la +150 ms) se adaugă
ultimul.

**Precizie măsurată.**

- Benchmark offline al motorului de producție (pasul 28, pagină de benchmark în browser, audio sintetic):
  eroare medie de 0.33 ms la 0.5x și 0.62 ms la 0.75x, abatere standard de aproximativ 0.48 ms. La 1x,
  ieșirea prin bypass s-a potrivit exact (431.784 de eșantioane, diferență 0).
- Benchmark de spike pe o melodie de 3 minute (ADR-0003, ADR-0004): eroare medie de 0.03 ms la 0.5x și
  0.45 ms la 0.75x după calibrare, drift de -0.01 ms/min la 0.5x.
- Drift-ul și latența pe dispozitive reale nu au fost măsurate; acoperă asta lista de verificare a
  ascultării de către utilizator (pasul 32).

**Căutare (seek) și pauză.** Un seek trimite un mesaj care apelează `reset()` pe stretcher; primele ~60 ms
după seek sunt o scurtă fade-in. Pauza raportează `srcPos`, deci ceasul merge cu ~60 ms * viteza înainte
la pauză. La reluare apare un mic pas înapoi (~20 ms), până la primul raport „playing”. `ClockEstimator`
ignoră rapoartele mai vechi decât ultimul mesaj `play`, ceea ce rezolvă parțial problema.

**Notă de securitate.** Worklet-ul compilează WASM și folosește `new Function` pentru a încărca modulul
Signalsmith inclus în proiect. CSP trebuie să permită `'unsafe-eval'` și `'wasm-unsafe-eval'` pentru
originea aplicației, iar fiecare resursă trebuie să vină de pe același server, din cauza `require-corp`.

## 9. Cursorul și auto-scroll

Cursorul este un element DOM mutat cu `transform` din `requestAnimationFrame`, nu prin starea React, deci
nu redesenează pagina. Linia curentă se află la aproximativ 30% de la marginea de sus. O derulare manuală
suspendă auto-scroll-ul pentru trei secunde. Cursorul este desenat pe `--bg`, deoarece accentul bordo pe
culoarea suprafeței are un contrast prea mic (2.5 până la 2.8:1, sub 3:1).

## 10. Împachetarea (ADR-0002)

- **PyInstaller 6.22.3, `--onedir`, două executabile** care partajează un singur folder `_internal`, prin
  un `MERGE` al două analize: `TabStudio.exe` fără consolă și `tabstudio-worker.exe` cu consolă.
  `--onefile` ar extrage aproximativ 1.5 GB la fiecare pornire. PyInstaller rulează cu `uv run --with`, deci
  nu este fixat în `pyproject.toml`; versiunea este fixată în `build.ps1`.
- **Colectate:** bibliotecile enumerate în ADR-0002 (librosa, demucs, beat_this, basic_pitch, soundfile,
  soxr, onnxruntime, numba, torchaudio și altele), plus `webview`, `clr_loader` și `pythonnet`.
- **`vcruntime140_threads.dll`** este copiat din System32 în pachet. `torch_cpu.dll` îl importă, iar un
  Windows curat nu îl are (`WinError 126` în spike). Licența sa este listată în
  [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) ca fiind de verificat.
- **`torch_cpu.dll` duplicat.** DLL-ul apare de două ori, identic octet cu octet, la aproximativ 295 MiB
  fiecare. Scriptul de build elimină copia din `_internal\` după verificarea hash-ului. S-a verificat că
  worker-ul rulează și fără ea.
- **Dimensiune.** `dist\TabStudio` a măsurat 1.29 GB înainte de eliminarea duplicatului. Dimensiunile finale
  ale folderului și ale instalatorului nu sunt încă măsurate.
- **Căi în mod înghețat (frozen).** `paths.models_dir()` se rezolvă la `<folderul exe>\models`; frontend-ul
  este `<folderul exe>\frontend`. `configure_runtime_env()` setează `NUMBA_CACHE_DIR` și `TORCH_HOME` sub
  `%LOCALAPPDATA%\TabStudio\cache`, înainte ca numba și torch să fie importate.
- **Verificare offline.** Rularea spike-ului în Windows Sandbox (fără adaptor de rețea) a încărcat toate
  cele trei modele și a terminat pipeline-ul; `network_reachable: false` (ADR-0002). Rularea în Sandbox a
  build-ului final face parte din Pasul 39 și nu a fost încă făcută.

**Instalatorul** (`packaging/installer.iss`, Inno Setup):

- `PrivilegesRequired=lowest`, instalat sub `{localappdata}\Programs\TabStudio`; fără administrator.
- LZMA2 ultra64 cu compresie solidă.
- Verifică cheile de registru WebView2 din HKLM și HKCU; instalează bootstrapper-ul Evergreen din
  `packaging/assets/` doar dacă fișierul este prezent.
- La dezinstalare, întreabă dacă să ștergă `%LOCALAPPDATA%\TabStudio` (implicit: se păstrează).
- **Încă necompilat:** Inno Setup nu este instalat pe calculatorul de dezvoltare, deci instalatorul nu a
  fost construit.

## 11. Bibliotecă și concurență

SQLite ține indexul. Scrierile trec printr-un `threading.RLock` la nivel de proces și `BEGIN IMMEDIATE`, cu
timeout de 30 de secunde. Un test de stres rulează 4 + 4 fire; a trecut în 10 din 10 rulări și eșuează fără
lock (progress.md, pasul 20).

`delete` redenumește mai întâi folderul melodiei în `<id>.deleting` și apoi îl șterge, deci un crash lasă un
folder recognoscibil, pe care `rebuild_index` îl curăță.

Lacune cunoscute (progress.md): starea de redare (`last_position_sec`, `last_speed`) există doar în index,
deci ștergerea `library.db` o pierde; RLock acoperă doar firele dintr-un singur proces; `DELETE` concurent cu
un import nou nu este serializat; pe Windows, nepoții unui worker deja ieșit nu pot fi opriți fără un Job
Object.

## 12. Strategia de testare

- **Marcare.** Testele care rulează modele AI sau durează mai mult de 5 secunde poartă `@pytest.mark.slow`.
- **Verificări prin mutații.** Fiecare pas este verificat de un verificator care aplică mutații la cod și
  vede ce teste pică. Exemple din progress.md: pasul 19, 40 de mutanți, 37 uciși, restul echivalenți; pasul
  23, 51 de mutații, 43 ucise; pasul 24, 53 de mutanți, 45 uciși. Supraviețuitorii au fost fie echivalenți,
  fie au dus la teste noi.
- **Fișiere golden** în `backend/tests/golden/`: randarea ASCII a TAB-ului, un fragment alphaTex din
  fixture și JSON-ul cu baseline-ul de calitate.
- **Regresie de calitate.** Șapte teste lente compară metricile cu baseline-ul. O scădere mai mare de 0.02
  eșuează, iar se aplică și praguri absolute (note F1 >= 0.9 pe curat, >= 0.7 pe distorsionat, beat F >= 0.9
  pe fiecare fixture). Pragurile sunt valorile inițiale din pasul 22 al planului și mai au nevoie de
  confirmarea utilizatorului.
- **Teste cu subprocesul real.** Unele comportamente ale CLI-ului (curățenia stdout-ului, închiderea pipe-ului)
  au fost găsite doar rulând worker-ul real, nu pipeline-uri mock-uite. Acele defecte sunt motivul pentru care
  rulările reale fac parte din fiecare poartă.
- **Verificări în browser.** Frontend-ul are teste Vitest (351 la poarta Fazei C) și a fost verificat într-un
  browser real, împotriva serverului Python. Ferestra WebView2 și dialogurile native nu sunt încă verificate
  automat; sunt pe lista de verificare a utilizatorului.
- **Totaluri la poarta Fazei C:** 790 de teste backend (non-slow) și 351 de teste frontend au trecut; lint-ul
  și verificarea de tipuri au fost curate.

## 13. Decizii și ADR-uri

| ADR | Decizie | Stare |
|---|---|---|
| [ADR-0001](adr/0001-dependency-pins.md) | Dependențe fixate, uv, fără TensorFlow, fără FFmpeg (libsndfile citește și scrie mp3). | acceptat |
| [ADR-0002](adr/0002-packaging.md) | PyInstaller `--onedir`, două executabile. Planul B (Python portabil) nu a fost necesar. | acceptat |
| [ADR-0003](adr/0003-time-stretcher.md) | Signalsmith Stretch, ocolit la 1x, în locul SoundTouch. | acceptat, confirmat prin test de ascultare |
| [ADR-0004](adr/0004-cursor-sync.md) | Cursor propriu, corecție `srcPosAudible`, sursă de tick-uri `absolutePlaybackStart`. | acceptat, confirmat prin test de ascultare |
| [ADR-0005](adr/0005-local-http-server.md) | Server Starlette local cu COOP/COEP, nu un pod JavaScript. | acceptat |

Indexul ADR-urilor, cu rezumate dintr-o linie, este în [docs/adr/README.md](adr/README.md).

## 14. Puncte deschise

- Validare cu chitară reală: una sau două melodii reale cu TAB cunoscut și verificări de ascultare la 0.5x
  și 0.75x.
- Subset GuitarSet pentru o verificare independentă a digitației (descărcare în așteptarea aprobării
  utilizatorului).
- Rulări pe PC curat: rularea în Windows Sandbox a build-ului final și un al doilea PC cu Windows.
- Compilarea instalatorului (necesită Inno Setup 6) și măsurarea dimensiunii instalatorului.
- Lista de verificare WebView2 (crossOriginIsolated, rata de eșantionare, dialoguri native, consum de memorie).
