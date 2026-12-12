> Traducere din versiunea în engleză (01-guide-en.md). Dacă diferă, versiunea în engleză are prioritate.

# Ghid de utilizare TabStudio

Acest ghid acoperă instalarea TabStudio, importarea unei melodii, folosirea playerului și rezolvarea
problemelor frecvente. Pentru fundalul tehnic, vezi [Cum funcționează](05-how-it-works-ro.md) și
[analiza detaliată](06-deep-dive-ro.md).

TabStudio creează un TAB de chitară **ciornă** (draft) dintr-un fișier audio. Tratează rezultatul ca
pe un punct de plecare și verifică-l în raport cu înregistrarea.

## 1. Instalare

1. Descarcă `TabStudio-Setup-x.y.z.exe` de pe pagina GitHub Releases.
2. Rulează instalatorul. Se instalează doar pentru utilizatorul tău și nu cere drepturi de
   administrator.
3. Dacă Windows afișează „Windows protected your PC”, apasă **More info**, apoi **Run anyway**.
   Instalatorul nu este încă semnat digital.
4. Pornește TabStudio din meniul Start sau din pictograma de pe desktop.

Cerințe: Windows 10/11 x64, 8 GB RAM, aproximativ 3 GB de spațiu liber pe disc.

## 2. Importarea unei melodii

Apasă **Import** (importare) în bara de navigare din partea de jos a ferestrei.

| Opțiune | Ce face |
|---|---|
| Audio file (fișier audio) | Un fișier mp3, wav, flac sau ogg, de până la 10 minute. |
| Title (titlu) | Titlul melodiei. Implicit este numele fișierului. |
| Artist | Artistul. Dacă numele fișierului arată ca `Artist - Title`, artistul se completează automat din el. |
| Tuning (acordaj) | **Standard** (E A D G B E), **Eb** (fiecare coardă coborâtă cu un semiton) sau **Drop D** (coarda cea mai joasă acordată pe D). |
| Guitar source (sursa chitarei) | Ce stemuri (piste separate) sunt transcrise pentru notele de chitară: `guitar`, sau `guitar+other`, care folosește și stemul separat „other”. Dacă partea de chitară lipsește din TAB, încearcă cealaltă opțiune. |

Odată ce apeși start, bara de progres arată etapa curentă (de exemplu „Separating”) și progresul
general. Prima importare a unei melodii este pasul cel mai lent. Pe un PC obișnuit durează aproximativ
3 până la 20 de minute pentru o melodie de 4 minute; este o estimare planificată, care nu a fost încă
măsurată pe un PC curat.

**Cancel (anulare).** Apasă cancel ca să oprești o importare. Procesul AI este oprit, iar importarea nu
se finalizează. Rezultatele parțiale rămân în cache, deci următoarea importare a aceluiași fișier
continuă mai repede.

**Un import pe rând.** Cât timp rulează o importare, nu poți porni alta. Așteaptă să se termine sau
anuleaz-o.

**Reimportarea.** Importarea din nou a aceluiași fișier refolosește rezultatele din cache. Dacă modifici
doar acordajul, rulează din nou doar pasul final, rapid.

Când importarea se termină, melodia se deschide în player.

## 3. My songs (melodiile mele)

Apasă **My songs** în bara de navigare.

- **Search (căutare):** scrie o parte din titlu sau din artist ca să filtrezi lista. Căutarea nu ține
  cont de majuscule și minuscule.
- **Open (deschidere):** apasă pe o melodie ca să o deschizi în player. TabStudio reține ultima poziție
  și ultima viteză pentru fiecare melodie.
- **Delete (ștergere):** șterge folderul melodiei și intrarea ei din bibliotecă. Ștergerea nu poate fi
  anulată.

## 4. Player

| Control | Ce face |
|---|---|
| **Space** | Redare sau pauză. |
| **[** și **]** | Următoarea viteză de redare mai mică / mai mare (funcționează și pe layout-urile de tastatură unde aceste taste scriu alte litere, de exemplu cel românesc). |
| Seek bar (bara de derulare) și timpul | Sari la orice punct din melodie. |
| **Click a note** (apasă o notă) pe TAB | Mută cursorul și redarea la nota respectivă. |
| **0.5x / 0.75x / 1x** | Schimbă viteza fără să schimbe tonalitatea. |
| Mixer, **Mute** (mut) | Oprește o pistă. |
| Mixer, **Solo** (solo) | Auzi doar pistele cu solo. |
| Mixer, volume (volum) | Reglează nivelul unei piste. |

**Tracks (piste).** Mixerul are șase piste: chitară, voci, bas, tobe, restul (pian și alte instrumente)
și click (un metronom construit din bătăile detectate).

**Solo rule (regula solo).** Dacă cel puțin o pistă are solo, auzi doar pistele cu solo. În caz contrar,
pistele oprite sunt tăcute, iar celelalte se aud la nivelul lor de volum.

**Click track (pista click).** Pista click pornește oprită. Pornește-o ca să auzi bătaia.

**Auto-scroll.** TAB-ul urmărește cursorul. Dacă derulezi manual, auto-scroll se oprește pentru trei
secunde.

**Loop (buclă).** Butonul de buclă este prezent, dar dezactivat în această versiune.

Panoul din dreapta poate fi restrâns, ca TAB-ul să aibă mai mult spațiu.

## 5. Settings (setări)

Apasă **Settings** în bara de navigare.

- **Latency offset (decalaj de latență) (-150 până la +150 ms).** Mută cursorul față de sunet, ca să
  compensezi întârzierea audio, de exemplu la căștile Bluetooth. Folosește clickul de calibrare (un
  metronom) ca să aliniezi sunetul și cursorul la ureche, apoi ajustează glisorul. O valoare pozitivă
  mută cursorul înainte (mai târziu în melodie); o valoare negativă îl ține în urmă.
- **Default tuning (acordaj implicit).** Acordajul preselectat la importarea unei melodii (Standard, până
  îl schimbi). Sursa chitarei este preselectată ca „Guitar track only”.

Setările sunt salvate în `settings.json` (vezi secțiunea 8).

## 6. Export în Guitar Pro (.gp)

Apasă **Export .gp** în bara de sus, alege unde să salvezi fișierul și deschide-l în TuxGuitar sau
MuseScore. Folosește editorul ca să corectezi notele, ritmurile sau digitația greșite.

## 7. Ajutor și diagnostic

Apasă **Help** în bara de navigare. Dacă raportezi un bug, apasă **Copy diagnostics**. Se copiază un text
cu versiunea aplicației, sistemul de operare și ultimele 50 de linii din jurnalul aplicației. Lipește-l
în raport.

## 8. Unde se află datele tale

Toate datele sunt stocate în `%LOCALAPPDATA%\TabStudio`, care este de obicei
`C:\Users\<you>\AppData\Local\TabStudio`:

| Cale | Conținut |
|---|---|
| `library.db` | Indexul melodiilor tale. Poate fi reconstruit din folderele melodiilor. |
| `settings.json` | Setările tale. |
| `logs\app.log` | Jurnalul aplicației. |
| `logs\worker-<song_id>.log` | Jurnalul procesului AI pentru o melodie. |
| `cache\` | Cache-uri de rulare ale bibliotecilor numba și PyTorch. |
| `library\<song_id>\` | Un folder pentru fiecare melodie: audio-ul, stemurile separate, analiza și `song.json`. |

Modelele AI sunt instalate lângă program, în folderul `models` din locația de instalare.

**Dezinstalare.** Dezinstalatorul elimină programul. Te întreabă dacă vrei să ștergi și biblioteca de
melodii și setările. Răspunsul implicit este **No**, care le păstrează.

## 9. Depanare

Dacă o importare eșuează, eroarea include un cod. Caută codul în tabelul de mai jos.

| Cod | Înseamnă | Ce să faci |
|---|---|---|
| `input_not_found` | Fișierul nu mai există la calea pe care ai selectat-o. | Alege din nou fișierul. |
| `unsupported_format` | Fișierul nu poate fi citit ca fișier audio. | Convertește-l în mp3, wav, flac sau ogg și importă din nou. |
| `too_long` | Fișierul are mai mult de 10 minute. | Taie melodia la 10 minute sau mai puțin. |
| `decode_failed` | Audio-ul nu a putut fi decodat, de exemplu pentru că fișierul este defect. | Încearcă fișierul din sursa originală. Dacă tot eșuează, folosește **Copy diagnostics** și include calea jurnalului worker-ului afișată în eroare. |
| `model_missing` | Un fișier de model AI lipsește din folderul `models`. | Reinstalează TabStudio. |
| `out_of_memory` | Calculatorul a rămas fără memorie în timpul procesării. | Închide celelalte programe și încearcă din nou. TabStudio are nevoie de cel puțin 8 GB RAM. |
| `internal` | O eroare neașteptată. | Folosește **Copy diagnostics** din Help și include-o în raport. |

Alte probleme:

- **Aplicația spune că o importare este deja în curs.** Poate rula o singură importare odată. Așteaptă
  să se termine sau anuleaz-o.
- **Sunetul și cursorul nu sunt sincronizate.** Ajustează decalajul de latență în **Settings**
  (secțiunea 5).
