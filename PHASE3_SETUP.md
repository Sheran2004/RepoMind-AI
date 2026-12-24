# RepoMind AI v0.3.0 — Architecture engine

Upgrade for a working Phase 2 installation. Keep both projects separate: PrivateMind AI on backend port 8001, RepoMind AI on backend port 8002, RepoMind frontend on 5173.

## Install

Stop both RepoMind servers with Ctrl+C. Download this upgrade to Downloads. Back up existing source and the project SQLite file before overlaying the new files.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase2-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests -Destination $backup -Recurse
Copy-Item .\frontend\src -Destination "$backup\src" -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase3-Upgrade.zip" -DestinationPath "." -Force
```

The archive overlays app/main.py, two graph modules, Phase 3 tests, the Phase 2 health-version assertion, and three frontend source files. It does not modify the stored source data, database schema, package.json, virtual environment or node_modules. The new App.tsx includes the Phase 2 lint fix and port 8002. Review your backup if you made other App.tsx customizations.

## Backend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected: 17 tests pass. http://127.0.0.1:8002/api/health returns version 0.3.0. Architecture endpoint: GET /api/repositories/{repo_id}/architecture.

## Frontend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm ls cytoscape
npm run lint
npm run build
npm run dev
```

Cytoscape was installed during Phase 1. If npm ls says the package is missing, run `npm install cytoscape` then retry lint/build. The frontend uses Cytoscape directly; no new graph library or AI API is required. Keep the frontend on port 5173. If VITE_API_URL is set, it must point to the RepoMind backend on port 8002.

## Verify Architecture

1. Open http://localhost:5173 and click Architecture.
2. Select RepoMind-Phase2-Demo. Files view: 7 nodes (5 source files plus 2 manifests), 3 unique directed edges and import references, 0 circular groups, 2 isolated nodes, 4 weak components.
3. Click services.py: fan-in 1, fan-out 1, coupling 2, instability 0.50. Inspect the source and click connected nodes.
4. Try Hierarchy, Force directed and Circle layouts; zoom/pan; search; language, isolated and focus filters; export JSON and visible PNG. Folder modules group files by immediate parent path.
5. Import `samples\RepoMind-Phase3-Cycle-Demo.zip` directly from the existing project. No code execution is necessary. Files mode should report 4 nodes, 3 unique edges, 4 references, 1 circular group containing 2 nodes (a.py and b.py), 1 isolated node and 2 weak components. Enable Cycles only; evidence should highlight the two reciprocal links. Select the GitHub repository as an additional real-world test.

## Interpretation and limitations

- File edges represent indexed, resolved local import statements. External and unresolved imports, API calls, databases, dynamic runtime dependencies and unsupported source files are excluded; JavaScript/TypeScript parsing is heuristic.
- Edge counts deduplicate identical source-target pairs. Reference counts preserve import occurrences. Each edge shows up to 25 evidence records. Self-imports are excluded, consistent with Phase 2.
- Fan-in/out count distinct incoming/outgoing nodes. Coupling is their sum. Instability is fan-out/(fan-in+fan-out), undefined for isolated nodes. Strongly connected components identify cyclic groups, rather than enumerating every simple cycle. Folder-level aggregation can introduce apparent cycles; check the file-level view.
- For performance, at most 250 matching nodes and 1,000 matching links are drawn at once; filters help narrow large repositories. Metrics and JSON cover all indexed nodes and unique edges. PNG exports the current viewport. Graphs and source are local-only; JSON contains file paths and import evidence, not full source text. Review exported files before sharing.
- The graph engine is read-only and uses the existing Phase 2 index. Phase 1 records must be reindexed as before. No database migration is needed for this upgrade. No health/risk predictions are claimed.
- Backend: 17 tests passed in the development environment (7 Phase 3 tests, 10 Phase 2 regressions). Frontend TSX bundled with external UI packages; the complete npm TypeScript build, lint and real Cytoscape rendering still need verification on Windows.
- Next: Phase 4 Change Impact Simulator utilizing reverse dependency traversal and explainable risk estimates.
