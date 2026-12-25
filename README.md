# RepoMind AI

**Local-first repository intelligence and explainable change-impact research platform**

RepoMind AI turns an indexed source snapshot into an interactive repository workspace. It integrates static dependency graphs, change-impact simulation, review signals, local code retrieval, cited AI answers, and experiments on graph-derived change-risk features. It never executes imported repositories.

RepoMind AI is a B.Tech CSE final-year project demonstration and reproducible research prototype. The ML model was trained on synthetic graph outcomes, not verified production failures. The original full local release is v1.0; the free hosted release is v1.4.0.

## Live cloud demo and local edition

- **Website:** [repomind-ai-46gi.onrender.com](https://repomind-ai-46gi.onrender.com)
- **Cloud source:** [`cloud-ai-beta`](https://github.com/Sheran2004/RepoMind-AI/tree/cloud-ai-beta) (v1.4.0; the running version is shown in the website header).
- **Full local release:** [`main`](https://github.com/Sheran2004/RepoMind-AI/tree/main) (single-user, loopback-only; optional Ollama). Follow the [fresh installation guide](#run-the-full-local-edition) for local use.
- Hosted deployment: Docker on Render Free, with Supabase Auth and a private quota ledger for the optional invited Gemini beta. No paid fallback.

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

### Using the cloud version (no installation)

No local Python, Node.js, Ollama, or API keys are needed for ordinary website visitors.

1. Start a temporary workspace. No account is needed for the static analysis features.
2. Import a public GitHub repository, upload a public-source ZIP, or load the bundled sample. Import only code you have permission to analyze; never upload secrets or confidential source.
3. Open a repository to refresh its GitHub snapshot, replace it with an archive, inspect evidence, or export a report.
4. Use **Download indexed ZIP** for a portable copy of indexed source files and manifests. It is not a complete original ZIP, database backup or report archive. **Save to browser** optionally retains up to two of these copies in that browser/device. **Saved copies → Restore ZIP** rescans a copy into the current temporary workspace.
5. Browser-saved copies are unencrypted and not synced with an account. They can be deleted from Saved copies, cleared by browser settings or lost through browser storage eviction. Ending a server workspace does not delete explicitly saved browser copies. Export before expiry if needed.

6. For cross-device saved source, start an empty workspace and open **Cloud account**. Public registration is enabled on the hosted demo following email verification setup. New users: enter your own email and a new 12–128-character password, click **Register**, open your verification email (check spam if needed), confirm, and return to **Sign in**. Existing users sign in directly with their own credentials. Import source, then select **Save to account**. End the workspace to sign out; restored source is reindexed with a new repository ID. Saved copies persist until deleted, subject to free service retention and account availability. Reports and vectors are not stored in the account.
7. In **Code Search**, build the lexical index and optionally **Build browser embeddings** (up to 256 chunks). Download the pinned MiniLM model and runtime on demand (about 48 MiB combined before HTTP compression). Embeddings and queries run on-device in a worker; vectors live in this page, not a server vector database. Hybrid fusion combines dense ranks and the top 30 BM25 hits. Larger repositories can still use lexical search.

### Free cloud limits and Gemini beta

- Maximum 2 active repositories per workspace; 30-minute server session.
- Archives: 3 MiB compressed, 6 MiB expanded, 400 entries, 2 MiB indexed source, 25,000 source lines. Source is never executed.
- Guests are isolated by temporary server-side sessions. Temporary server data disappears on expiry, service restart or free-tier spin-down. Explicit saved account copies use the private Supabase database: two copies per account, 3 MiB per copy, 32 copies and 48 MiB raw ZIP bytes total. Free-tier backups and availability are not guaranteed.
- The optional Gemini beta requires an approved adult professional developer in an eligible free-API region, their own invited Supabase account and explicit consent. Never share the administrator's password. Gemini remains allowlisted by account ID, independent of storage registration. On the hosted demo, storage registration uses Supabase email confirmation through custom SMTP. Public storage registration does not grant Gemini beta access. There is no self-service password reset UI; contact the operator if recovery is needed. For self-hosting, the setup guide starts with registration disabled until the operator configures and tests email confirmation.
- Current application defaults: 3 AI attempts per account per day, 10 shared attempts per day, at least 60 seconds between calls. Attempts include failed provider requests. Reset is midnight Pacific time (13:30 IST during Pacific standard time, 12:30 IST during daylight time). Google provider quotas may be lower or change independently.
- The Gemini model is `gemini-3.1-flash-lite` in this deployment. Free Gemini may use submitted material to improve its products. The beta sends only the approved unchanged synthetic sample and preset questions; imported ZIP and GitHub code, credentials and account data are not sent to Gemini.
- All secrets are backend environment variables. See [Phase 13A](PHASE13A_FREE_AI_SETUP.md), [Phase 13B key migration](PHASE13B_KEY_MIGRATION.md), [Phase 14 cloud upgrade](PHASE14_CLOUD_UPGRADE.md), and [Phase 15 cloud accounts and semantic search](PHASE15_CLOUD_ACCOUNTS.md).
- Free hosting is capacity-limited and may sleep or pause; it is not a production SLA. See [Render Free](https://render.com/docs/free) and [Supabase pricing](https://supabase.com/pricing).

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

## Full local architecture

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

Use the `main` branch for this mode (not the hosted Docker service).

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

### Cloud preview and hosted smoke

From an existing cloud branch checkout with its Python and npm dependencies installed on Windows (see [Phase 15](PHASE15_CLOUD_ACCOUNTS.md)):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind_cloud.ps1
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py
```

For the live service after deploying v1.4.0:

```powershell
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py --base-url "https://repomind-ai-46gi.onrender.com"
```

The updated smoke script expects 33 checks on v1.4.0 (29 on v1.3.0, 23 on v1.2.1), creates only isolated synthetic test workspaces and does not call Gemini. Development verification: 174 backend unit/API tests, 33 local full-stack smoke checks, lint, browser inference on the synthetic sample using actual pinned MiniLM artifacts, and local Postgres-compatible migration/role/quota testing. Release validation on 25 December 2026: the project owner reported 174/174 backend tests, successful lint/build, 33/33 hosted smoke checks, cloud-account sign-in/save/restore, browser semantic/hybrid search, public registration, email confirmation and sign-in with a new account. These are development/demo checks, not an independent security audit, load test or guarantee of future free-service availability.

## Main local API endpoints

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
- The full local edition has no authentication or multi-user isolation; use it on localhost only. The separate cloud edition implements bounded, isolated temporary sessions and optional confirmed storage accounts and separate invited beta authentication. Neither edition is a production security certification.

## Academic project title

**RepoMind AI: A Local Repository Intelligence Platform with Explainable Static Change Impact Analysis, Code Retrieval and Synthetic ML Risk Evaluation**

A functional local prototype, not an assertion of research novelty or validated production failure prediction.
