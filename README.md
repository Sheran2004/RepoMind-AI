# RepoMind AI

**Local-first repository intelligence and explainable change-impact research platform**

RepoMind AI turns an indexed source snapshot into an interactive repository workspace. It integrates static dependency graphs, change-impact simulation, review signals, local code retrieval, cited AI answers, and experiments on graph-derived change-risk features. It never executes imported repositories.

RepoMind AI is a B.Tech CSE project and reproducible research prototype. The ML model was trained on synthetic graph outcomes, not verified production failures.

## Choose your edition

- **[Use online now (v1.4.0)](https://repomind-ai-46gi.onrender.com)**: free public demo with optional verified cloud accounts, browser semantic search and no installation.
- **[Run locally (v1.0)](https://github.com/Sheran2004/RepoMind-AI/tree/main)**: full single-user edition with local SQLite and optional offline Ollama. Follow [the installation guide](#run-the-full-local-edition) below.
- **[Cloud source and operator documentation](https://github.com/Sheran2004/RepoMind-AI/tree/cloud-ai-beta)**: separate hosted implementation; no need to merge or replace the local branch.

| Feature | Full local | Free cloud v1.4.0 |
|---|---|---|
| Import public GitHub source | Yes | Yes, small repositories |
| Import / replace ZIP and refresh GitHub snapshot | Yes | Yes, public-source ZIP only, 3 MiB limit |
| Architecture, static impact, debt, security, reports | Yes | Yes, bounded static analysis |
| ML risk and synthetic research | Yes | Yes, synthetic benchmark only |
| BM25 lexical and evidence-only search | Yes | Yes |
| Dense semantic / hybrid retrieval | Ollama all-minilm | Optional in-browser MiniLM q8; 256 chunks, hybrid uses top 30 BM25 hits |
| Generated AI answers | Local Ollama, arbitrary indexed repository | Invited Gemini beta, unchanged bundled sample and preset questions only |
| Prospective observed-outcome registry | Local | Not enabled |
| Repository persistence | Local SQLite | Temporary 30-minute workspace; optional browser or account-saved indexed copies and downloadable ZIPs |
| User accounts | Single-user local | Guests for ordinary features; optional confirmed storage accounts; approved individual accounts for AI beta |

### Use the hosted edition (no installation)

1. Open [RepoMind AI v1.4.0](https://repomind-ai-46gi.onrender.com) and start a temporary workspace. The free instance may take time to wake.
2. For guest analysis, choose **Load sample**, **Import GitHub**, or **Import ZIP**. Only import authorized public-source code; do not upload private code or secrets.
3. For an individual cloud storage account, open **Cloud account** in an empty workspace, enter your own valid email and a new password of 12–128 characters, and click **Register**. Open the verification email (check spam if necessary), confirm your email, return to the site and click **Sign in**. Existing users sign in directly; never share the operator's credentials.
4. While signed in, import a repository, use **Save to account**, and restore the indexed ZIP from the account in a later fresh workspace. End the workspace to sign out. Browser-saved copies are separate from account copies.
5. For semantic or hybrid retrieval, open **Code Search**, build the lexical index, then optionally build browser embeddings. The first model/runtime download requires internet; inference runs in the browser worker. Lexical search remains available if the optional model fails.

No Python, Node.js, Ollama, Supabase account setup, or Gemini API key is needed for ordinary visitors. Registration is for saved public-source snapshots, not automatic access to the invited Gemini beta. Account password recovery has no self-service UI in this release; contact the project operator if needed.

The cloud edition has a 30-minute temporary workspace, two active repositories, public-source ZIPs up to 3 MiB, up to two saved snapshots per account (shared capacity also applies), and an optional browser index capped at 256 chunks. Account storage does not persist embedding vectors or reports. Hosted Ollama is not supported; Gemini generation is invited, sample-only and quota-limited. See the [cloud README](https://github.com/Sheran2004/RepoMind-AI/blob/cloud-ai-beta/README.md) for full limits and usage.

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

## Run the full local edition

### Fresh installation (Windows PowerShell)

Prerequisites: [Git](https://git-scm.com/), [Python 3.11](https://www.python.org/downloads/), [Node.js 22.23+ (or a compatible newer LTS)](https://nodejs.org/) and npm. Ollama is optional. Internet access is required for the initial package installation and optional model downloads.

```powershell
git clone --branch main https://github.com/Sheran2004/RepoMind-AI.git
cd RepoMind-AI
py -3.11 -m venv backend\venv
& .\backend\venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
Push-Location frontend
npm ci
Pop-Location
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind.ps1
```

Open **http://127.0.0.1:8002** after startup. The launcher builds the frontend and serves it with the local API; a second frontend server is not required. Press Ctrl+C to stop. For an existing installation, run just the launcher from the repository root. Use `-SkipBuild` only when a successful frontend build already exists. Keep this single-user service on localhost; it is not intended for public network exposure.

### Optional offline semantic search and AI

Install [Ollama](https://ollama.com/) and open its desktop app, or run `ollama serve` in a separate terminal if it is not already running. Download the models once:

```powershell
ollama pull all-minilm
ollama pull qwen2.5:1.5b
# Optional larger model, if your computer has enough RAM:
ollama pull qwen2.5:3b
ollama list
```

Import a ZIP (for example `samples/RepoMind-Integration-Demo.zip`), open **Code Search**, build the lexical index, and then build the optional dense index. Select semantic or hybrid retrieval. In **AI Assistant**, check local models, choose Qwen, ask a question, and inspect the cited source lines. Input source stays in the local application/Ollama; after installation and model downloads, local ZIP analysis and local inference can work without internet. Public GitHub import requires internet. Lexical search and static analysis do not need Ollama. See [Phase 7](PHASE7_SETUP.md), [Phase 8](PHASE8_SETUP.md), and [Phase 11](PHASE11_SETUP.md) for further examples, upgrade instructions and private database backup.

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
- The local edition has no authentication or multi-user isolation; use it on localhost only. For remote access use the separate bounded cloud edition, not a publicly exposed local server.

## Academic project title

**RepoMind AI: A Local Repository Intelligence Platform with Explainable Static Change Impact Analysis, Code Retrieval and Synthetic ML Risk Evaluation**

A functional local prototype, not an assertion of research novelty or validated production failure prediction.
