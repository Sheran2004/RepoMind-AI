# RepoMind AI v1.0.0 | Final local release

Requires installed Phase 10, including its model/report and existing npm/Python dependencies. This overlay preserves indexed repositories, search indexes, research outcomes and model assets. No new application dependencies. This is a local single-user release, not an authenticated hosted service.

## 1. Install (Windows PowerShell)

Stop Vite and FastAPI with Ctrl+C. Ollama may stay running.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase10-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src, .\scripts -Destination $backup -Recurse
if (Test-Path .\README.md) { Copy-Item .\README.md $backup }
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase11-Upgrade.zip" -DestinationPath "." -Force
```

If REPOMIND_DB_PATH is configured, back up that database instead. Never copy a live SQLite database; stop the server or use the SQLite backup script.

## 2. Verify backend/frontend

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test*.py" -v

cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
```

Expected **127 tests**, all passing. Original pytest-style scanner tests were converted to unittest. Development verification: 127 tests passed, actual live loopback API integration passed, static HTML/asset delivery tested with fixtures, frontend TSX/JS/CSS syntax bundling passed with dependencies externalized. Verify actual npm lint/build and browser behavior on your Windows PC.

## 3. Start single-server local release

```powershell
cd "$HOME\Downloads\RepoMind-AI"
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind.ps1
```

The launcher finds the existing Python venv, checks dependencies, builds Vite and starts FastAPI on 127.0.0.1:8002. ExecutionPolicy Bypass applies to this PowerShell process only; review the script and do not change the machine-wide policy. If you already ran npm build successfully add -SkipBuild to reuse it. Open http://127.0.0.1:8002 (not 5173). Ctrl+C stops the server. No separate Vite dev server is required.

Manual alternative:

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --workers 1
```

Vite development mode remains supported: run backend at 8002, npm run dev at 5173. Production uses relative /api paths and the existing local origin. No public network exposure, authentication, tenant isolation or cloud model provider has been implemented.

## 4. Browser checks

1. Open http://127.0.0.1:8002. Version tag: v1.0 · LOCAL.
2. Open Workspace Report. Confirm SQLite, ML model and current research report ready. Select any indexed repo and Generate report. Verify counts and Export JSON. Report aggregates one read transaction's snapshot with no source excerpts or combined failure score.
3. Check Architecture, Impact Analysis, ML Risk, Research Lab, Technical Debt, Security, Code Search and AI Assistant navigation.
4. Optional manual demo: import samples/RepoMind-Integration-Demo.zip. It has six recognized source files, one manifest, four resolved edges. Select integration_demo/core.py for interface change: three reachable dependents, one direct, two transitive, max depth two. Never label this synthetic demo as observed real-world data.
5. Build lexical index and search "calculate cart total subtotal discount"; try AI Assistant lexical evidence-only. Ollama is optional for semantic retrieval and generation.

## 5. Full integration check

With release running, open second PowerShell:

```powershell
cd "$HOME\Downloads\RepoMind-AI"
py -3.11 .\scripts\phase11_smoke.py --output .\benchmarks\phase11_smoke_local.json
```

Expected **17 checks**, all_passed true and cleanup deleted. Script checks release health, built UI HTML/JS asset, upload, architecture, impact, ML features, debt/security, lexical index/retrieval, evidence-only assistant, research status and combined report. It uploads a unique temporary demo and deletes only that repository/index. If cleanup failed, remove only its displayed temporary repository ID. It does not execute imported code, need Ollama or change existing repository/research records.

Use --api-only in Vite development (14 checks, skips three production asset checks). Included benchmarks/phase11_development_integration.json records 14 passing checks against actual isolated Uvicorn API and temporary database. No actual user source/data is included.

## 6. Back up private data

```powershell
cd "$HOME\Downloads\RepoMind-AI"
py -3.11 .\scripts\backup_repomind.py
```

SQLite backup API creates consistent copy in backups folder with integrity check and repository/research count. Existing backup files are never overwritten. It honors REPOMIND_DB_PATH, accepts --source to choose the database and --output for new backup path. Backup files contain private indexed source, metadata, vectors and research notes. Keep them private, never commit/share.

For restore: stop server and preserve current DB using script first. Move current database and any remaining .db-wal and .db-shm sidecars together out of active directory; copy verified backup into active DB path, launch and verify counts. Never mix sidecars from different databases or restore while server is running.

## 7. GitHub and deployment

Read final README.md. Merge missing patterns in RELEASE_IGNORE.txt into your actual .gitignore before staging. Review git status --short. Never commit source snapshots, DB/backups, .env files, private benchmark/review exports, virtual environments or node_modules. This overlay intentionally preserves your existing package.json, lockfile and backend requirements.

Public hosting would require authentication, access controls, isolated per-user storage, abuse controls, capacity/secret handling, deployment security review and a configured LLM on the host. Local Ollama and SQLite are intended for this laptop's workload. No public URL is created.
