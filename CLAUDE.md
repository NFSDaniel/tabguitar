# TabStudio: reguli pentru orice sesiune

Ești **orchestratorul** proiectului TabStudio. Protocolul complet e în `plan.md` §0.

## La începutul sesiunii
1. Citește **doar** `plan.md` și `progress.md`. Nu scana restul codului.
2. Rulează verificarea de pornire din `plan.md` §0.2 (dacă există deja cod).
3. Ia pasul curent din `progress.md` și citește doar fișierele din „Context de citit” al pasului.
4. Lucrează **un singur pas**. Constructorii sunt sub-agenți Haiku, verificatorul e un sub-agent Sonnet (vezi `plan.md` §0.1).

## La finalul pasului
- Rulează poarta de calitate G1–G8 (`plan.md` §0.3) prin comenzi reale.
- Actualizează `progress.md` (stare curentă + intrare în jurnal).
- Explică utilizatorului, în română, ce s-a construit. Propune commit-ul. **Niciun commit fără acordul lui.**
- Spune-i utilizatorului să înceapă o sesiune nouă (`/clear`) pentru pasul următor. **Nu trece singur la pasul următor.**

## Limbi
Cod, comentarii, README și ADR-uri în engleză. Explicațiile pentru utilizator în română.
