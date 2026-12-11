# progress.md — TabStudio

> Se citește la începutul fiecărei sesiuni, împreună cu `plan.md`. Regulile de actualizare sunt în `plan.md` §0.4.

## Stare curentă

- **Pasul curent:** 2. Căi, descărcarea modelelor, încărcare offline (nu a început)
- **Ultimul pas trecut:** 1. Scheletul repo-ului, mediul Python, lockfile (PASS, o singură sesiune, fără iterații de reparare)
- **Ultimul commit:** — (repo git inițializat, dar niciun commit încă; commit-ul Pasului 1 așteaptă acordul utilizatorului)
- **Ce funcționează:** mediul Python 3.11 reproductibil (`uv`), toate pachetele AI se importă, torch CPU, fără TensorFlow, MP3 citit/scris prin soundfile (fără FFmpeg), Basic Pitch rulează pe ONNX.
- **Comenzi utile** (uv nu e în PATH; instalat cu `pip install --user uv`, deci `python -m uv` sau adaugă `C:\Users\Daniel\AppData\Roaming\Python\Python311\Scripts` în PATH):
  - `uv sync --project backend --locked`
  - `uv run --project backend python scripts/check_env.py`
  - `uv run --project backend pytest -q -m "not slow"`
  - `uv run --project backend ruff check .` și `uv run --project backend ruff format --check .`
- **Dependențe instalate (versiuni fixate):** torch 2.15.0+cpu, torchaudio 2.11.1+cpu, demucs 4.0.1, basic-pitch 0.4.0, beat_this 1.1.0 (git b95c8ab), numpy 2.4.6, onnxruntime 1.32.0, soundfile 0.14.0 (libsndfile 1.2.2), soxr 1.2.0, setuptools 80.10.2 (<81). Detalii în [ADR-0001](docs/adr/0001-dependency-pins.md).
- **Probleme cunoscute / datorii:**
  - `uv pip check` raportează o singură „incompatibilitate”: basic-pitch cere `tensorflow`, absent intenționat (override în `pyproject.toml`). Așteptat, documentat în ADR-0001.
  - Basic Pitch și resampy afișează avertismente la import (CoreML/TFLite/TF lipsă, `pkg_resources` depreciat). Inofensive.
  - torchaudio 2.11.1 cu torch 2.15.0: versiuni diferite, dar funcționează. De urmărit la Spike A (împachetare).
  - `ruff.toml` și `.gitattributes` în rădăcină nu erau în lista pasului (justificate în jurnal).
- **Decizii deschise (le decide utilizatorul):** niciuna. Luate: interfața în engleză, licență MIT.
- **Pregătiri ale utilizatorului:**
  - [x] Pasul 1: acord pentru instalarea `uv` (instalat prin pip, vezi jurnal).
  - [ ] Pasul 4: activarea funcției Windows „Windows Sandbox” (necesită admin și restart).
  - [ ] Pasul 22: 1–2 melodii mp3 rock cu chitară clară + TAB-ul lor cunoscut, pentru comparație.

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
