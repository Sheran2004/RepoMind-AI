# RepoMind AI | Phase 1 application overlay

This archive contains application files to merge into your existing `C:\Users\asus\Downloads\RepoMind-AI` project. It does not include npm dependencies or Python environments. It intentionally does not replace your frontend `package.json` or Vite config.

## Install on Windows PowerShell 5.1

1. Close both dev servers and back up anything you have already edited inside `frontend/src`.
2. Extract this ZIP so that `backend/app/main.py` and `frontend/src/App.tsx` are directly inside your existing RepoMind-AI project (not in a nested `repomind_starter` folder).
3. In PowerShell terminal 1:

```powershell
cd C:\Users\asus\Downloads\RepoMind-AI\backend
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

4. In PowerShell terminal 2:

```powershell
cd C:\Users\asus\Downloads\RepoMind-AI\frontend
npm run dev
```

5. Open http://localhost:5173 and verify API http://127.0.0.1:8000/api/health.
6. Import a ZIP file of a small source repository. It will count recognized source files, source lines, programming languages and simple TODO/FIXME/eval markers. These are heuristics, **not** a security audit.

## Important limits

- ZIP max 15 MiB; total declared uncompressed size max 30 MiB; maximum 2,000 entries; source file max 1 MiB.
- Only ZIP upload is implemented. GitHub import, architecture graph, technical debt intelligence, impact prediction, and AI are still upcoming phases.
- Archive files are never extracted or executed. SQLite metadata is stored locally in `storage/repomind.db`.
- Not production hardened. No authentication yet. Run backend on localhost only.
- Frontend uses the CSS included in this overlay, so the installed Tailwind package is not required to render this dashboard.

## Run scanner tests

```powershell
cd C:\Users\asus\Downloads\RepoMind-AI\backend
.\venv\Scripts\Activate.ps1
python -m pytest tests -q
```

## npm audit

Run `npm audit` from `frontend`, then use `npm audit fix` (without `--force`) and recheck. Inspect unresolved advisories separately.
