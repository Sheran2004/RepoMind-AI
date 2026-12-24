# RepoMind AI v0.4.0 — Change Impact Simulator

Upgrade for a working Phase 3 installation. PrivateMind backend stays on 8001, RepoMind backend on 8002, RepoMind frontend on 5173.

## Install

Stop both RepoMind development servers with Ctrl+C. Place the upgrade ZIP in Downloads.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase3-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase4-Upgrade.zip" -DestinationPath "." -Force
```

This overlay adds the impact API and simulator, upgrades the health version and test expectations, and adds the Impact Analysis page. It preserves the database schema, repository index, venv, npm packages, Phase 3 ArchitecturePage.tsx (including your text-max-width fix), and the preceding App.tsx port/ESLint fixes. Review the backup if you made other local modifications to App.tsx.

## Backend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected: 27 tests pass (10 Phase 4, 7 Phase 3, 10 Phase 2). Version check: http://127.0.0.1:8002/api/health -> 0.4.0.

## Frontend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173. No new packages or API keys are needed. If VITE_API_URL is configured, keep it pointed to the RepoMind backend on port 8002. Build and lint must pass before considering the UI fully verified.

## Test the simulator

### Included Phase 4 demo

1. Import `samples\RepoMind-Phase4-Impact-Demo.zip` directly, without extracting it.
2. Open Impact Analysis. Pick RepoMind-Phase4-Impact-Demo, then select `impact_demo/models.py`.
3. Change category: Implementation / behavior. Maximum depth: All reachable depths. Click Simulate change.
4. Expect 1 changed file, 1 direct dependent, 3 transitive dependents, 4 affected files, 3 maximum reverse-import hops, 3 nodes with no graph path, 2 suggested tests. Review priority: 40.9/100 Moderate (heuristic).
5. Select an affected graph node or Inspect from the table. Check the shortest witness and import source path/line evidence.
6. Change maximum depth to 1 and simulate again: 1 displayed affected file, 3 beyond depth, full reach still 4; score stays 40.9. Switch back to all reach.
7. Select `impact_demo/models.py` and `impact_demo/service.py` together. Expect 2 changed seeds, 3 affected files, 2 direct and 1 transitive dependent.
8. Verify both suggested tests: test_service.py is graph-reachable, test_models.py is only a filename match. Try Export JSON and CSV.

### Existing Phase 3 cycle demo

Choose RepoMind-Phase3-Cycle-Demo, select cycle_demo/a.py and simulate. Expect 2 direct dependents (b.py, consumer.py), no duplicate visits, 1 touched cyclic group, and no impact path to isolated.py.

## API

POST /api/repositories/{repo_id}/impact

Example JSON body:
```json
{
  "changed_paths": ["impact_demo/models.py"],
  "change_type": "implementation",
  "max_depth": null
}
```

Optional expected_scanned_at protects against stale snapshots. The frontend passes it from the currently loaded file list. Select up to 20 indexed file paths. Change types: implementation, interface, deletion, documentation. Depth: null (all) or integer 1–50. The API is read-only and never edits source.

## Method and scope

- Original architecture links point importer -> referenced file. Multi-source breadth-first traversal uses reverse links, changed file -> dependents. Each affected node appears once, with one shortest witness chain and line-level import evidence; other paths can exist. Selected seeds are excluded from affected counts.
- Review priority is a fixed 0–100 heuristic. Factors: up to 40 from reachable share, up to 20 from direct dependents (5 per direct node), up to 10 from maximum shortest-path depth (2 per hop), 15 if any changed/reachable node belongs to a cyclic group, and 0/7/12/15 from user-selected documentation/implementation/interface/deletion category. Levels: Low <25, Moderate <50, High <75, Very high otherwise. Category does not alter graph reach. This is a transparent triage score, not a calibrated probability or trained ML prediction.
- Review priority and test recommendations use the full reachable graph even when displayed affected nodes are depth-limited. Unreached files may still be affected through runtime/unresolved relationships.
- The graph renders one shortest-witness forest, drawing up to 180 nodes. Full in-scope affected results are in the paginated table and JSON/CSV exports. Test suggestions are capped at 100, ranked by graph evidence before filename similarity; they do not establish test coverage.
- No code is executed or changed; no AI API or Git history model has been added. File path-based evidence is incomplete for dynamic and unresolved imports, runtime API contracts, database services, and files skipped in the index. Do not treat static reach as a guaranteed actual breakage prediction.
- Backend tests ran successfully in the development environment (27 tests). TSX syntax bundled with external UI packages; complete npm build/lint and browser operation need verification on the Windows laptop.
