# RepoMind AI Phase 2 (v0.2.0)

This is an upgrade overlay for the existing Phase 1 Windows project, not a fresh installation. It preserves the installed Python virtual environment, npm packages, package.json, Vite configuration and the existing database. Backend port: 8001; frontend port: 5173.

## 1. Stop both development servers and back up Phase 1

Copy the downloaded upgrade ZIP into Downloads. Open PowerShell 5.1:

```powershell
$root = "$HOME\Downloads\RepoMind-AI"
cd $root
$backup = "$HOME\Downloads\RepoMind-AI-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
Copy-Item .\frontend\index.html -Destination $backup
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\project-repomind.db" }
if (Test-Path "$HOME\Downloads\storage\repomind.db") { Copy-Item "$HOME\Downloads\storage\repomind.db" "$backup\legacy-repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase2-Upgrade.zip" -DestinationPath $root -Force
```

Phase 1 used an incorrect parent directory for its SQLite file: it was usually in Downloads/storage/repomind.db. Phase 2 copies that database into RepoMind-AI/storage/repomind.db at startup if the project-local database does not already exist. The original remains untouched. If both database files already exist, Phase 2 uses the project-local database; contact me before merging or overwriting them.

Phase 2 now uses Python's standard-library SQLite store in backend/app/store.py rather than the previous ORM access layer. The old Phase 1 database.py and models remain for reference, but the new API uses the new store. New tables are created without deleting existing repositories/findings.

## 2. Start the backend and run tests

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p test_phase2.py -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Open http://127.0.0.1:8001/api/health and confirm version 0.2.0. Swagger: http://127.0.0.1:8001/docs.

## 3. Frontend (second terminal)

Phase 2 uses a native read-only React code viewer, not Monaco. Remove the unused Monaco package implicated in the earlier npm audit before running the frontend.

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm uninstall @monaco-editor/react monaco-editor
npm audit
npm run build
npm run dev
```

If npm audit reports anything remaining, send the output. Do not apply audit fix --force. Open http://localhost:5173. Keep the frontend at port 5173; if Vite chooses another port, stop the other server before continuing.

## 4. Test locally

- Select the existing Phase 1 repository and click **Index original ZIP**. Upload the original sample ZIP. This retains that repository ID instead of making a duplicate.
- Click **Import ZIP** and select `samples\RepoMind-Phase2-Demo.zip` under the project root. Do not extract the demo archive before importing it.
- Confirm the demo contains 5 recognized source files, 7 indexed files including manifests, 3 resolved local links, and 2 maintenance findings. Framework/technology detection includes React, Vite and FastAPI. Open the file explorer, select a file, view symbols and imports, then select the Dependencies tab.
- Click **Import GitHub** and use a small public repository that you own or have permission to access. Only an HTTPS github.com/owner/repo URL is accepted. The default branch snapshot is downloaded; no Git hooks or untrusted code are executed. Select Refresh GitHub to fetch the latest snapshot, or Replace ZIP to replace a local archive. Delete removes the local index after confirmation.
- Once verified, send screenshots of the repository details and dependency tab plus the build/test output.

## Scope and limits

- Python structural analysis uses the AST; JS/TS symbol/import extraction uses bounded heuristic patterns, not complete parsing or semantic resolution. Other recognized languages have file/line statistics only. Dynamic imports, aliases, monorepo resolution rules, multiline JS imports and many class methods may be missed. Framework detection is approximate.
- Maximum archive 15 MiB, 2,000 entries and 30 MiB declared uncompressed data. Individual supported files are saved up to 1 MiB; structural parsing skips files above 256 KiB. Per-file and global structural limits apply. Files with unsupported extensions, oversized files, binaries, non-UTF-8 text, dependency folders and common secret-file names are skipped. Not every secret can be recognized.
- Source text is stored in plaintext in the project's local SQLite database. Never upload sensitive files or credentials. This is a single-user, localhost-only development application, not production-hardened or authenticated. Do not bind the backend to 0.0.0.0 or deploy it publicly.
- A failed refresh or replacement does not remove the preceding database snapshot. Legacy metadata is preserved, but Phase 1 didn't save actual source; reindex the original ZIP to see files.
- The architecture graph, change impact simulator, advanced debt/security scanning, AI assistant, Git history, pull request review and research benchmarking are still upcoming. The dependency list is a real intermediate result for building the graph next.
- Backend 10 automated tests passed in a Python 3.12 environment. GitHub network behavior was tested with mock HTTP responses; live GitHub import must be verified on your laptop. TSX syntax/bundling was checked with external UI dependencies; the complete npm build and visual browser test must be run on your Windows setup.
