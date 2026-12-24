# RepoMind AI v0.9.0: supervised change-risk research

Requirements: working Phase 8 with RAG-v2 patch. No new Python or npm packages, no cloud service, no database migration. The trained logistic regression is implemented with Python standard-library math for lightweight reproducibility on the user's Windows PC.

## What is implemented

- Static features from the same resolved reverse-import graph and full scope as Phase 4.
- A ten-feature L2-regularized binary logistic regression trained via full-batch gradient descent, not a fixed risk-point formula.
- A reproducible synthetic dataset (80 generated graphs, 15 scenarios per graph, 1,200 total; 960 rows train and 240 held out).
- Labels from a toy randomized dependent-break simulation. Each graph has hidden edge sensitivities; change category controls transmission strength. A positive label means at least one non-selected dependent broke in that simulated process. This is not a historical observed defect label.
- Group-disjoint 80/20 split (64 vs 16 graphs); standardization and weights are learned only from training data. The fixed decision threshold is 0.5.
- Evaluation against majority class and Phase 4 heuristic >= 50 as comparison baselines (different decision rule/target).
- Dashboard: file selection, category, learned score, static score, feature contributions, training-range warnings, evaluation/confusion, and prediction JSON export.

The model output is a synthetic-target score on a 0–100 scale. It is NOT calibrated probability of actual breakage. Test recall at threshold 0.5 is 32% (34 false negatives of 50 positives). Majority accuracy is already 79.17% due to class imbalance. The heuristic baseline has better recall and F1 in this experiment, although lower accuracy and precision. Treat the model as a research baseline, not a production gate.

## Installation

Stop RepoMind FastAPI and Vite (Ctrl+C). Ollama can stay running.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase8-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase9-Upgrade.zip" -DestinationPath "." -Force
```

Existing SQLite repositories and search indexes stay intact. Overlay adds ML service/API, pretrained JSON model, dashboard, training/benchmark scripts, dataset, report, sample; replaces main.py and App.tsx for integration and earlier test files' health-version assertions only. Phase 8 RAG engine files are not overwritten.

## Backend

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected 93 tests (81 existing plus 12 new). Health version 0.9.0. Full backend tests passed in the development environment. UI TypeScript/JS/CSS syntax bundling passed with external dependencies; full npm type check/lint needs verification on your PC.

## Frontend (separate terminal)

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173 and select **ML Risk** in the sidebar.

1. Import samples/RepoMind-Phase9-ML-Demo.zip via Import ZIP.
2. Select this repository on ML Risk. Model status should say Loaded.
3. Select ml_demo/models.py, Interface / signature, click Calculate ML score.
4. Expected 4 potentially affected, 1 direct dependent, 3 farthest hops. In the supplied artifact the learned score is 22.63 and heuristic points 55.0; low learned score does not prove safety.
5. Repeat documentation for same file (2.59 model score), and isolated implementation (4.91). Structural reach is unchanged for the former; no dependent reached for isolated.
6. Inspect feature contributions and model evaluation; export JSON to capture a scenario.
7. Existing Phase 4 demo also works; choosing other repositories can cause extrapolation beyond training ranges.
8. Run the smoke benchmark:
```powershell
cd "$HOME\Downloads\RepoMind-AI"
py -3.11 .\scripts\phase9_benchmark.py --output .\benchmarks\phase9_local_smoke.json
```

Expected all_features_match true. Compares known static graph facts and records scores, not actual failures. If repository duplicates exist use --repo-id for a Phase 9 demo.

## Reproduce the training experiment

The model is already trained. Optional: stop backend first, then from project root:
```powershell
py -3.11 .\scripts\phase9_train.py
```
This deterministically rewrites backend/app/ml_assets/phase9_model.json, datasets/phase9_synthetic_graphs.csv and benchmarks/phase9_synthetic_evaluation.json. Use --output-root to keep an alternate copy. The training run is CPU-only, no packages beyond the installed backend. Identical generated model and dataset bytes were reproduced in the development environment.

## API routes

GET /api/ml-risk/model
POST /api/repositories/{repo_id}/ml-risk/predict
Body: changed_paths (1–20 paths), change_type (implementation/interface/deletion/documentation), expected_scanned_at (optional snapshot revision).
The prediction endpoint is read-only, obtains one consistent architecture snapshot, uses full static reach and rejects a stale expected snapshot. No Ollama or external network call.

## Research continuation

See research/phase8_benchmark_observations.md for actual locally reported Phase 8 numbers and qualitative shortcomings. Phase 10 should collect real outcome-labelled repository changes (with temporally and repository-disjoint evaluation), compare algorithms and baselines, account for class imbalance, tune thresholds using a separate validation set, and evaluate citation correctness/coverage independently of mere reference validity. Do not use this synthetic score as proof of real defect probability.
