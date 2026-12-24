# RepoMind AI v0.10.0: Research Lab

Requires installed Phase 9, including its training script and model. Phase 10 adds a research dashboard, independent synthetic validation/holdout benchmark, a shallow decision tree comparison, prospective outcome registry, and manual RAG answer review. No new Python/npm dependencies, external APIs, or source execution.

## 1. Install

Stop FastAPI and Vite with Ctrl+C. Ollama may stay running.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase9-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src, .\scripts, .\benchmarks -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase10-Upgrade.zip" -DestinationPath "." -Force
py -3.11 .\scripts\phase10_benchmark.py
```

The benchmark generates fresh synthetic rows and recalculates the bundled report against your actual Phase 9 model fingerprint, which is especially important after retraining on a different platform. The Phase 9 model weights are never rewritten. The originally bundled metrics are shown below; small floating-point differences across platforms are possible. Existing repositories/indexes remain unchanged. The backend creates a new table, research_records, on startup; its records are independent of the imported repositories.

## 2. Backend and frontend

Terminal 1:

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected 113 backend tests. Health version 0.10.0. These 113 tests passed in the development environment. The full UI syntax/CSS bundle was checked with dependencies externalized; run actual npm lint/build locally.

Terminal 2:

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173 and click **Research Lab**. No additional sample repository is required for this phase's synthetic experiment.

## 3. Synthetic experiment

The original model is frozen. 30 newly generated validation graphs (450 changes, 100 positive) and 30 separate holdout graphs (450 changes, 89 positive) use distinct seeds 100013 and 100039. These are separate from the 80 original Phase 9 graph groups, but use the same simulation process.

Threshold tuning: fixed grid 0.05 through 0.95, maximize F2 on the validation data only (recall emphasized); ties choose precision, then higher threshold. Evaluate each method on the independent holdout. The tree is CART-style, maximum depth 3, minimum leaf 20, Laplace-smoothed leaves. It is fitted only on the same original 960 training rows and tuned only on new validation graphs. It is a comparison, not deployed scoring. The always-negative baseline reflects the original negative majority.

| Method | Threshold | Accuracy | Precision | Recall | F1 | F2 | FP | FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Logistic fixed | .50 | 86.44% | 86.84% | 37.08% | .520 | .419 | 5 | 56 |
| Logistic tuned | .15 | 69.56% | 38.89% | 94.38% | .551 | .734 | 132 | 5 |
| Impact heuristic | 50/100 | 67.33% | 35.35% | 78.65% | .488 | .632 | 128 | 19 |
| Always negative | N/A | 80.22% | 0% | 0% | 0 | 0 | 0 | 89 |
| Tuned tree | .20 | 65.11% | 35.83% | 96.63% | .523 | .721 | 154 | 3 |

Logistic ROC-AUC .903094; tree .888932. Logistic Brier .098933; tree .101577 (synthetic targets only). Lower threshold improved recall with substantially more false positives. It did not improve ROC-AUC or change probability ranking. Phase 9 live ML Risk still uses its original fixed threshold, not the tuned research threshold. No threshold is validated for actual software failures. Re-running the benchmark regenerates JSON report and CSV rows in the project, not new independently sampled evidence because seeds are fixed.

Click Export JSON and expand the validation threshold sweep.

## 4. Observed outcomes: empty by design

This is a prospective observational protocol, not retrospective mining and not an automated validation system. The registry starts with no real outcomes. Do NOT label demo repositories as actual failures or use generated graphs as observed evidence.

1. Import the genuine **before-change** ZIP/snapshot of a real project, not the demo. Use the same stable project key for every change to that project, ideally owner/repository.
2. In Research Lab > Observed outcomes, give the planned change/PR ID and actual before-change revision, select planned changed files and category. Attest and capture before you know the outcome. Backend calculates features and scores from the chosen indexed snapshot, records its timestamp, model fingerprint, graph features and selected paths.
3. After the actual change is tested, record the observed time plus two distinct passing baseline/after-change evidence references (CI/test IDs, commit references, reports) and a short note describing comparable checks/dependents and attribution. Use 1 only for a non-selected dependent that newly breaks attributable to the change. Use 0 only for no newly failed dependent within adequately checked comparable scope. Uncertain, insufficient coverage, unrelated or unverified outcomes remain pending. Do not paste secrets or internal source.
4. Labels and evidence are user-attested, not independently checked. Records and their outcomes are immutable except explicit deletion. Export before deletion, and remember deleting the source repository does not delete registry records. Duplicate project/event IDs are rejected; the app cannot independently recognize project aliases or prove evidence truth.
5. To obtain an exploratory observed benchmark, collect a minimum of 10 completed records and 2 distinct projects in each of two chronological groups (at least 20 records across 4 projects), with both outcome classes per split. Plan **validation first**, allow all validation outcomes to finish, then start capture for new projects in the test wave. The last validation outcome must precede the first test capture. Captures with the wrong model fingerprint and pending outcomes are excluded. The closest balanced time-ordered group split is chosen without labels; insufficient data stays unscored. An evolving registry is exploratory; freeze a final cohort before any confirmatory evaluation.

The registry evaluates the frozen synthetic logistic model, compares heuristic and always-negative baselines, tunes on observed validation only, but does NOT retrain a real model. No claim of actual predictive performance is supported before properly collected evidence. Scores should never gate deployment.

## 5. Optional RAG factual-support review

Phase 8's benchmark is extended with source IDs/path/line ranges (no source excerpts). The retrieval and citation-coverage statistics remain unchanged in definition. To re-run the small demo and prepare review:

```powershell
cd "$HOME\Downloads\RepoMind-AI"
py -3.11 .\scripts\phase8_rag_benchmark.py --mode hybrid --model qwen2.5:3b --output .\benchmarks\phase10_rag_3b.json
py -3.11 .\scripts\phase10_rag_review.py prepare --benchmark .\benchmarks\phase10_rag_3b.json --output .\benchmarks\phase10_rag_3b_review.json
```

Open the review JSON. Fill reviewer, answer_rating and answer_note for each question, plus rating and note for every claim. Inspect the source mappings (same snapshot/line ranges) and the original code. Allowed answer ratings: complete_correct, partial_correct, incorrect, unanswered. Claim ratings: supported, unsupported, uncertain. Do not edit original question/claim/source fields. Valid citations are not necessarily factual support. Then run:

```powershell
py -3.11 .\scripts\phase10_rag_review.py score --benchmark .\benchmarks\phase10_rag_3b.json --review .\benchmarks\phase10_rag_3b_review.json --output .\benchmarks\phase10_rag_3b_scored.json
```

Repeat for qwen2.5:1.5b if desired; change all output names accordingly. Review evidence before assigning ratings, not merely answer text. Four synthetic questions are a smoke test; larger and independently authored question sets are needed for a credible research comparison. This is a manual review tool, not automatic factual validation. See research/phase10_evaluation_notes.md.

## API

- GET /api/research/synthetic
- GET /api/research/observations
- GET /api/research/observed
- POST /api/research/observations (repository ID, exact snapshot timestamp, changed paths, category, stable group, event ID, baseline revision, attested true)
- POST /api/research/observations/{id}/outcome (strict binary label, observed_at with timezone, before/after evidence references, note, attested true)
- DELETE /api/research/observations/{id}

All data locally stored in existing SQLite; no CI/GitHub network requests are initiated by these routes, no source code executed. Export captures metadata, not source contents. This registry supports prospective research, not automatic proof of evidence.
