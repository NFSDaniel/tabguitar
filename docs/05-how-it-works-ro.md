> Traducere din versiunea în engleză (03-how-it-works-en.md). Dacă diferă, versiunea în engleză are prioritate.

# Cum funcționează TabStudio

Este un ghid accesibil pentru cei curioși să afle ce se întâmplă între „încarc un mp3” și „TAB-ul de
chitară derulează în timp ce melodia se redă”. Nu sunt necesare cunoștințe de teorie muzicală sau de
programare. Pentru detaliile de inginerie, vezi [analiza detaliată](06-deep-dive-ro.md).

## Ideea de bază

O melodie este un amestec de mai multe instrumente: voci, tobe, bas, chitară și claviaturi, toate
odată. Pentru a produce un TAB de chitară, TabStudio face trei lucruri:

1. **Separă** amestecul în piste distincte, ca chitara să poată fi auzită singură.
2. **Ascultă** pista de chitară și notează ce note sunt cântate și când.
3. **Redă melodia** și mută un cursor de-a lungul TAB-ului, ca să poți urmări.

Totul rulează pe calculatorul tău. Niciun sunet nu este trimis nicăieri.

## Pipeline-ul, etapă cu etapă

Importul unei melodii parcurge cinci etape, în ordine:

| Etapă | Ce face, în cuvinte simple |
|---|---|
| **Decode** (decodare) | Deschide mp3-ul sau wav-ul și stochează o copie curată, necomprimată. |
| **Separate** (separare) | Un model AI împarte melodia în piste separate: chitară, voci, bas, tobe și restul (claviaturi și alte instrumente). |
| **Transcribe** (transcriere) | Un al doilea model AI ascultă pista de chitară și notează: ce notă, când începe și cât durează. |
| **Beats** (bătăi) | Un al treilea model AI găsește bătaia și măsurile, ca notele să se alinieze cu ritmul muzicii. |
| **Build song** (construire a melodiei) | Curățare, grilă ritmică și digitație. Rezultatul este un singur fișier de melodie, pe care playerul îl înțelege. |

Separarea ia cel mai mult timp. Cea mai mare parte din progresul importului se consumă în această etapă.

### De ce să separăm pistele?

Transcrierea unui mix complet este mult mai grea. Tobele, vocea și basul sună toate deodată și îl
derutează pe cel care ascultă. O pistă de chitară separată este mai ușor de transcris. Pistele
separate sunt și ce auzi în mixer, deci poți opri tobele ca să exersezi peste ele sau poți pune solo pe
chitară ca să auzi ce cântă.

## De la note la poziții pe gât

O notă este o înălțime a sunetului, dar chitara poate cânta aceeași înălțime în mai multe locuri. Același
E poate fi cântat în coarda liberă, pe coarda subțire cea mai înaltă, sau la pragul 5 de pe coarda B,
sau în alte locuri.

TabStudio alege o digitație după o regulă simplă: preferă poziții apropiate, ca mâna să nu fie nevoită
să sară pe tot gâtul. Favorizează și forme comune, precum power chords (acorduri de putere), pe care
chitariștii de rock le cântă mult. Rezultatul este un prag și o coardă pentru fiecare notă.

Digitațiile sunt o estimare. Unele note au mai multe poziții rezonabile, deci TAB-ul poate diferi de cel
pe care l-ar alege un chitarist. Este unul dintre lucrurile pe care le corectezi în fișierul exportat.

## Menținerea cursorului sincronizat

Playerul nu pornește pur și simplu un cronometru când apeși Play. În schimb:

- Motorul audio raportează cât de departe în melodie se află sunetul pe care îl auzi.
- Harta bătăilor (din etapa Beats) transformă acest timp într-o poziție în partitură.
- Cursorul este plasat la acea poziție pe TAB.

Deoarece cursorul urmărește sunetul pe care îl auzi, nu un cronometru, rămâne pe nota corectă chiar dacă
calculatorul este ocupat. Un mic **decalaj de latență** (latency offset) din Settings compensează
întârzierea dispozitivului audio, ca să poți alinia cursorul la ureche.

## De ce schimbările de viteză păstrează tonalitatea

Dacă încetinești o înregistrare pur și simplu redând-o mai lent, scade și tonalitatea. Exersarea lentă
este mult mai ușoară cu tonalitatea originală.

TabStudio folosește un **time stretcher** (instrument de întindere a timpului): un instrument care
schimbă viteza audio-ului, dar păstrează aceeași tonalitate. Playerul suportă 0.5x, 0.75x și 1x. La 1x,
stretcher-ul este ocolit, deci audio-ul trece neschimbat.

Două lucruri contează pentru exersare: cursorul trebuie să rămână aliniat cu sunetul la viteze mici, iar
sunetul nu trebuie distorsionat. TabStudio verifică ambele lucruri prin măsurători, nu prin estimări.

## De ce funcționează offline

Modelele AI sunt descărcate o singură dată, când programul este construit, și sunt verificate față de
amprente cunoscute (sume de control SHA-256). Apoi sunt stocate lângă program. Când folosești TabStudio,
încarcă modelele de pe disc și nu contactează niciodată internetul. Asta înseamnă și că înregistrările
tale nu părăsesc niciodată calculatorul.

## Cache-ul: de ce a doua importare este rapidă

Separarea și transcrierea sunt lente, deci TabStudio salvează rezultatul fiecărei etape. Dacă imporți din
nou același fișier, rezultatele salvate sunt refolosite. Dacă modifici doar acordajul, rulează din nou
doar etapa finală, rapidă.

## Limite de care trebuie să ții cont

- TAB-ul este o **ciornă**. AI-ul poate rata note, își poate greși ritmul sau poate alege o digitație
  neobișnuită.
- Rezultatele au fost măsurate, până acum, pe audio sintetic. Înregistrările reale încă sunt testate.
- AI-ul rulează pe procesor (CPU). O melodie de 4 minute durează câteva minute; melodiile mai lungi de
  10 minute sunt respinse.

Exportă în Guitar Pro (`.gp`) ca să corectezi ciorna în TuxGuitar sau MuseScore.
