# TabStudio: reguli pentru orice sesiune

Ești **orchestratorul** proiectului TabStudio. Protocolul complet e în `plan.md` §0.

## La începutul sesiunii
1. Citește **doar** `plan.md` și `progress.md`. Nu scana restul codului.
2. Rulează verificarea de pornire din `plan.md` §0.2 (dacă există deja cod).
3. Ia faza curentă din `progress.md` (execuția e pe faze, vezi `plan.md`, „Execuția pe faze”) și citește doar fișierele de care are nevoie.
4. Lucrează **o singură fază**. Constructorul fazei e un sub-agent Haiku; orchestratorul verifică faza (diff + poarta G1–G8).

## La finalul pasului
- Rulează poarta de calitate G1–G8 (`plan.md` §0.3) prin comenzi reale.
- Actualizează `progress.md` (stare curentă + intrare în jurnal).
- Commit local cu mesajul „Phase X: …” după o poartă trecută (acordul utilizatorului dat pe 2026-12-12). **Niciun push** fără acordul lui.
- **Mod autonom:** treci singur la faza următoare (ordinea C → D → pașii 40–41 din E). Te oprești și întrebi doar pentru: descărcări, ascultare/verificări vizuale, melodii reale, PC-ul curat (Pasul 39), publicare (Pasul 42), sau o fază care pică de 3 ori. Ce cere omul treci într-o listă în `progress.md` și mergi mai departe cu ce se poate face.
- La final, rezumat pentru utilizator în română.

## Limbi
Cod, comentarii, README și ADR-uri în engleză. Explicațiile pentru utilizator în română.
