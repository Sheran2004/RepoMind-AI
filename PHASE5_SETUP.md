# RepoMind AI v0.5.0: Technical Debt Engine

Upgrade for a working Phase 4 installation. RepoMind backend stays on port 8002; frontend on 5173. PrivateMind on 8001 is separate.

## Install

Stop both RepoMind servers with Ctrl+C. Place the upgrade ZIP in Downloads. Back up your Phase 4 source and database before extracting.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase4-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase5-Upgrade.zip" -DestinationPath "." -Force
```

This overlay adds the read-only debt API and UI, replaces app/main.py and frontend/src/App.tsx to register them, and updates prior health-version regression tests. No DB migration or new packages. It does not replace ArchitecturePage.tsx, ImpactPage.tsx, RepositoryInspector.tsx, package manifests, environment files, venv or stored repository data. If you made other App.tsx or main.py customizations, compare against the backup before proceeding.

## Backend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected: 37 tests pass. http://127.0.0.1:8002/api/health shows version 0.5.0.

## Frontend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173. If either lint or build fails, stop and capture the output. No new npm dependencies or AI key are required.

## Test Phase 5

1. Click Import ZIP and choose `samples\RepoMind-Phase5-Debt-Demo.zip` inside RepoMind-AI. Import the ZIP itself, not the upgrade ZIP, and do not extract the demo. Synthetic examples intentionally contain review signals; no need to run them.
2. Open Technical Debt and select RepoMind-Phase5-Debt-Demo. Balanced profile is selected automatically; click Run scan if needed.
3. Compare the expected values (verified through the real backend import and debt endpoint):

| Metric | Balanced | Strict |
|---|---:|---:|
| Indexed source files | 7 | 7 |
| Source lines | 52 | 52 |
| Parsed Python files | 6 | 6 |
| Python functions analyzed | 6 | 6 |
| Findings | 12 | 14 |
| High priority | 3 | 4 |
| Medium | 5 | 6 |
| Low | 2 | 2 |
| Info | 2 | 2 |
| Files flagged | 6 | 7 |
| Weighted review points | 50 | 62 |
| Estimated review time | 2h 45m | 3h 25m |
| Identical function groups | 1 | 1 |
| Circular groups | 1 | 1 |

4. Open Python functions: calculate_total() in debt_demo/checkout.py has approximate complexity 12, nesting 6, 7 parameters, 20 lines.
5. Under Findings, filter High and Inspect the complexity finding. Check the source excerpt and recommendation. Top review hotspot should be checkout.py.
6. Open Duplicate groups to see calculate_price() and calculate_reward(). Filter Architecture to inspect accounts.py and ledger.py cycle findings.
7. Select Strict; the report should rerun and include two additional findings in strict_only.py. Change back to Balanced, then try CSV and JSON exports.
8. Check Architecture and Impact Analysis with your earlier demos to verify navigation remains working.

## API

GET /api/repositories/{repo_id}/technical-debt?profile=balanced
GET /api/repositories/{repo_id}/technical-debt?profile=strict

The analysis reads a single SQLite snapshot. Existing source findings remain separate from this report; dashboard counts are not automatically overwritten. Missing repositories return 404, unindexed legacy repositories 409, invalid profile 422. Source does not run or change.

### Rules and scoring

Balanced/Strict thresholds:
- Approximate Python branch complexity >= 10/6, function length > 50/25 lines, nesting >= 4/3, parameters > 5/4.
- File length > 500/250 lines, line width > 120/100 characters, distinct local fan-out >= 8/5, total local coupling >= 12/8.
- Maintenance comments, bare except, possibly unused top-level Python imports, exact Python AST body duplication, graph cycle membership use profile-independent criteria.
- Severity weights: info 1, low 2, medium 4, high 8. Review-minute estimates are fixed illustrative per-rule assumptions, added across signals. Not measured remediation time, debt cost, probability, or a standardized maintainability score.
- AST clone detection compares matching parameters and bodies (excluding function names, positions, and leading docstrings), not semantic equivalence. Candidate unused imports are conservative and can be false positives. Other languages receive basic source heuristics and resolved-import graph metrics, not Python-style AST metrics.
- Python AST scans skip oversized (>256 KiB) or unparseable source and cap at 5,000 functions. The API shows up to 3,000 findings, 100 functions, 30 hotspots, 100 duplicate groups, up to 25 related items per finding and 100 analyzer warnings. Counts are based on generated signals before finding output caps. Index limitations and unresolved/dynamic relationships still apply. Compare snapshots using the same profile.
- Backend regression suite (37 tests) and actual demo import/analysis were verified in the development environment. TSX bundled successfully with external UI libraries; complete npm type-check/lint and browser verification on your Windows installation remain necessary.
