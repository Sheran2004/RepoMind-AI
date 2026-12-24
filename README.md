# RepoMind AI

**Local-first repository intelligence and explainable change-impact research platform**

RepoMind AI turns an indexed source snapshot into an interactive repository workspace. It integrates static dependency graphs, change-impact simulation, review signals, local code retrieval, cited AI answers, and experiments on graph-derived change-risk features. It never executes imported repositories.

This v1.0 local single-user release is designed for a B.Tech CSE final-year project demonstration and reproducible research prototype. The ML model was trained on synthetic graph outcomes, not verified production failures.

## Modules

| Module | Function |
|---|---|
| Repositories | Import public GitHub archive or ZIP; inspect files, imports, symbols and frameworks |
| Workspace Report | Single-snapshot architecture/debt/security/retrieval summary, JSON export and evidence navigation |
| Architecture | Directed dependency graph, import evidence, fan-in/out, coupling, strongly connected groups |
| Impact Analysis | Reverse-import traversal, shortest witness paths, test suggestions, heuristic review score |
| ML Risk | Frozen logistic model, standardized contributions and training-range warnings |
| Research Lab | Independent synthetic validation/holdout threshold comparison; separate prospective user-attested outcome registry |
| Technical Debt | Static maintainability, complexity, duplication and architecture signals |
| Security | Static review candidates and direct dependency declarations; withheld matched secret values |
| Code Search | BM25 lexical, optional local semantic, RRF hybrid retrieval |
| AI Assistant | Local Ollama generation with source citations, evidence-only mode and source-ID validation |

## Architecture

```mermaid
flowchart LR
  A["React + TypeScript UI"] --> B["FastAPI local API"]
  B --> C["ZIP / public GitHub import"]
  C --> D["Static scanner"]
  D --> E["Local SQLite snapshot"]
  E --> F["Dependency graph + impact"]
  E --> G["Debt + security review"]
  E --> H["BM25 / semantic retrieval"]
  F --> I["Frozen synthetic logistic model"]
  I --> J["Research experiments"]
  H --> K["Cited RAG assistant"]
  H -. "Optional embeddings" .-> L["Ollama all-minilm"]
  K -. "Optional generation" .-> M["Ollama Qwen 2.5"]
  J --> N["User-attested outcome registry"]
  F --> O["Workspace report"]
  G --> O
  H --> O
```

- React, TypeScript, Vite, Axios, Lucide icons, Cytoscape.
- Python, FastAPI, SQLite, HTTPX, AST and bounded regex analysis.
- Ollama: all-minilm embeddings; Qwen 2.5 1.5B/3B generation. Lexical retrieval, static analysis and lexical evidence-only need no Ollama.
- ML research: L2-regularized logistic regression, standardized feature contributions, shallow decision-tree comparison in standard-library Python.
- Local deployment: FastAPI serves the compiled same-origin frontend at 127.0.0.1:8002.

## Run

See [PHASE11_SETUP.md](PHASE11_SETUP.md) for the upgrade. This overlay preserves existing npm/Python package configuration and user data; does not contain installed packages or virtual environments.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind.ps1
```

Visit http://127.0.0.1:8002. Launcher uses your existing npm dependencies to build and starts the single-worker loopback API. Use -SkipBuild to reuse an existing build. Dev mode at 5173 remains supported.

## Evaluation and reproducibility

Reported/reproducible synthetic demo results, not production software measurements:

| Experiment | Result | Scope |
|---|---|---|
| Phase 7 retrieval | Hit@5 = 1.0; MRR@5 = 1.0 lexical, semantic, hybrid | Five synthetic queries, one labelled target per query; user-reported |
| Phase 8 RAG | All expected files retrieved 4/4; fully cited 3/4 for both Qwen models | Four synthetic questions; factual correctness and completeness not established |
| Phase 9 risk | Accuracy 82.5%, ROC-AUC .869, recall 32%, F1 .432 | 240 held-out synthetic scenarios (16 graphs); user-reproduced |
| Phase 10 fixed logistic | Accuracy 86.44%, recall 37.08%, F2 .419 | New 450 synthetic holdout rows |
| Phase 10 tuned logistic | Accuracy 69.56%, recall 94.38%, precision 38.89%, F2 .734 | Threshold .15 selected separately on 450 validation rows; 132 FP, 5 FN |
| Phase 10 tuned tree | Accuracy 65.11%, recall 96.63%, F2 .721 | Same synthetic split, independent threshold selection |
| Phase 11 integration | 127 unit/API tests; 14 live API-only checks passed | Functional development checks; Windows npm/browser integration awaiting local verification |

Reproduce with the earlier scripts in scripts/. Phase 10 does not overwrite the Phase 9 model or its fixed threshold. Real observed outcomes remain separate and empty until genuine pre-change captures and evidence-backed user-attested labels are recorded.

## Testing

```powershell
cd backend
python -m unittest discover -s tests -p "test*.py" -v
```

With local release running, from project root:

```powershell
py -3.11 .\scripts\phase11_smoke.py --output .\benchmarks\phase11_smoke_local.json
```

Use --api-only for Vite development. Smoke script creates a uniquely named temporary synthetic ZIP index and removes it, without executing repository code or generating answers.

## Main API endpoints

| Method | Path |
|---|---|
| GET | /api/health |
| GET | /api/system/status |
| GET | /api/repositories |
| POST | /api/repositories/upload |
| POST | /api/repositories/github |
| GET | /api/repositories/{id}/workspace-report |
| GET | /api/repositories/{id}/architecture |
| POST | /api/repositories/{id}/impact |
| POST | /api/repositories/{id}/ml-risk/predict |
| GET | /api/repositories/{id}/technical-debt |
| GET | /api/repositories/{id}/security |
| POST | /api/repositories/{id}/search-index |
| POST | /api/repositories/{id}/search |
| POST | /api/repositories/{id}/assistant/ask |
| GET | /api/research/synthetic |
| GET | /api/research/observed |
| POST | /api/research/observations |

Interactive API documentation at http://127.0.0.1:8002/docs when running (default Swagger UI assets may require internet).

## Research limitations and responsible use

- Resolved static import graph omits dynamic, unresolved, network and database relationships. Potentially affected files are not confirmed failures.
- Debt and security findings are candidates for human review; not measured effort, confirmed bugs, exploitation evidence or security certification. Declared versions are not resolved packages or CVE results.
- Retrieval may miss relevant code. Citation ID validity is not factual support; review against excerpts. Phase 8 small examples included incomplete/incorrect model answers.
- Synthetic scores are not real failure probabilities. Threshold tuning increases recall at the cost of false positives and does not validate real-world risk. Real research needs separately collected source-group/chronology-disjoint evidence. No real observed metrics are shipped.
- SQLite stores original source and research metadata. Do not import live secrets or unauthorized private code. Backups and exports must remain private.
- No authentication or multi-user isolation; use on localhost only. Public hosting requires additional hardening.

## Academic project title

**RepoMind AI: A Local Repository Intelligence Platform with Explainable Static Change Impact Analysis, Code Retrieval and Synthetic ML Risk Evaluation**

A functional local prototype, not an assertion of research novelty or validated production failure prediction.
