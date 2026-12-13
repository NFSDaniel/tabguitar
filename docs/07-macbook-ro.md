# Lucrul pe MacBook (ghid in romana)

Proiectul a fost construit pe Windows. Pe Mac **codul si testele ar trebui sa mearga**, dar pachetul
`.exe` / installer-ul nu (e doar pentru Windows). Nimic de aici nu a fost testat inca pe Mac.

## 1. O singura data: instaleaza uneltele

In Terminal (aplicatia "Terminal" de pe Mac):

```
# Homebrew (daca nu il ai): https://brew.sh
brew install git node@22 uv ffmpeg
npm install -g @anthropic-ai/claude-code    # optional: Claude Code in terminal
```

- Python 3.11 il instaleaza `uv` singur, nu trebuie sa-l pui tu.
- Cont GitHub: ruleaza `git config --global user.name "Numele tau"` si
  `git config --global user.email "emailul-tau"`.

## 2. Descarca proiectul (clone)

```
git clone https://github.com/<UTILIZATOR>/<REPO>.git
cd <REPO>
```

Se cere login GitHub o singura data (se deschide browserul). Repo-ul e public, deci clone-ul merge
fara login; login-ul trebuie doar pentru `git push`.

## 3. Pregateste proiectul

```
uv sync --project backend --locked          # instaleaza Python 3.11 + dependintele
uv run --project backend python scripts/fetch_models.py   # descarca modelele AI in models/ (mari!)
npm ci --prefix frontend
npm run build --prefix frontend
```

`models/` nu e in git (e prea mare), de aceea il descarci pe fiecare calculator.

## 4. Ruleaza aplicatia

```
uv run --project backend python -m tabstudio.app
```

Se deschide fereastra (pe Mac foloseste WebKit in loc de WebView2). Daca fereastra nu porneste, ruleaza
doar partea de interfata in browser:

```
npm run dev --prefix frontend      # http://127.0.0.1:5173
```

(are nevoie de backend pornit si de `VITE_BACKEND=http://127.0.0.1:<port>`, vezi `frontend/vite.config.ts`).

## 5. Ruleaza testele

```
uv run --project backend pytest -m "not slow"
uv run --project backend ruff check backend
npm test --prefix frontend
npm run lint --prefix frontend
```

## 6. Fluxul zilnic cu GitHub

Inainte sa lucrezi (aduce ce ai facut pe PC):

```
git pull
```

Dupa ce ai lucrat:

```
git status                      # vezi ce ai schimbat
git add -A
git commit -m "Ce am facut"
git push
```

Cand te intorci la PC-ul Windows: `git pull` si ai tot. **Regula de aur:** `git pull` la inceput,
`git push` la sfarsit, ca sa nu lucrezi pe doua variante diferite.

Daca `git pull` zice ca sunt conflicte, nu te panica: spune-i lui Claude "rezolva conflictele".

## 7. Claude Code pe Mac

In folderul proiectului scrie `claude`. Va citi `CLAUDE.md`, `plan.md` si `progress.md` si continua de unde
a ramas lucrul (starea e in `progress.md`, deci trebuie sa o dai cu push de pe PC inainte sa pleci).

## 8. Probleme posibile pe Mac

- `torch` vine din indexul CPU al PyTorch (`backend/pyproject.toml`); daca `uv sync` da eroare pentru Mac,
  spune-i lui Claude, se rezolva cu o mica schimbare in config.
- Datele (biblioteca de melodii) se salveaza in `~/AppData/Local/TabStudio` (calea de Windows adaptata);
  poti schimba cu variabila `TABSTUDIO_DATA_DIR=/calea/ta`.
- Fisierele mari (modele, `dist/`, `.venv/`, `node_modules/`) nu sunt in git; se regenereaza local.
