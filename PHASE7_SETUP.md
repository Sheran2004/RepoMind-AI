# RepoMind AI v0.7.0: Code Search & Local Embeddings

Upgrade for a working Phase 6 installation. RepoMind backend: port 8002; frontend: 5173. PrivateMind on 8001 is separate. Phase 7 adds a Code Search navigation page and persistent snapshot-specific retrieval index. No additional Python or npm packages are required.

## 1. Install upgrade

Stop RepoMind backend and frontend with Ctrl+C. Download the upgrade archive to Downloads.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase6-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase7-Upgrade.zip" -DestinationPath "." -Force
```

New SQLite tables code_search_indexes and code_search_chunks are created automatically when the backend starts. Original repository tables, scanned files, and prior modules are not replaced. New files include the search service/API and frontend page. Existing App.tsx and main.py are replaced to connect navigation/routes; compare any custom changes to your backup. The new page reuses Phase 5 debt.css style primitives.

## 2. Start backend

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected: 64 tests pass (49 earlier tests + 15 retrieval tests). Check http://127.0.0.1:8002/api/health for 0.7.0.

## 3. Start frontend

In a separate terminal:

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173. This upgrade was syntax-bundled with external UI packages in the development environment, not fully npm type-checked or linted there. Run both commands on Windows and report any errors.

## 4. Test lexical search first (no model required)

Import `samples\RepoMind-Phase7-Search-Demo.zip` using Import ZIP. Import the sample archive itself, not the upgrade archive. It is a synthetic code corpus; do not install or run its contents.

Open Code Search in the sidebar, choose RepoMind-Phase7-Search-Demo, then click Build lexical index.

Expected: index Ready, 8 code/manifest chunks, 7/7 indexed files covered, dense vectors Not built.

Choose Lexical · BM25 mode, All languages and submit each query:

| Query | Expected first result |
|---|---|
| password reset token expiry | search_demo/backend/auth.py |
| calculate shopping cart discount | search_demo/backend/cart.py |
| send order confirmation email | search_demo/backend/notifications.py |
| persist inventory stock quantity | search_demo/backend/storage.py |
| render user profile avatar | search_demo/frontend/Profile.tsx |

For the first query, first citation is search_demo/backend/auth.py:1-8, with create_password_reset_token symbol. Source lines in the demo are examples, not real credential values. Test TypeScript language filter, Path contains, top-k and JSON export.

## 5. Optional actual semantic and hybrid search

Use your existing Ollama installation. Check with:

```powershell
ollama list
```

If Ollama is not running, start the desktop app, or run `ollama serve` in a separate terminal. If that address is already occupied by Ollama, a second server is unnecessary.

Download the small embedding model:

```powershell
ollama pull all-minilm
ollama list
```

The Ollama model listing describes all-minilm:latest as approximately 46 MB, 512-token context. The download needs internet; the model is not included in the upgrade ZIP. Model size is not total runtime RAM. No account or paid API key is used by RepoMind.

Return to Code Search:
1. Click Check Ollama. It must show the local all-minilm:latest model.
2. Click Build embeddings. Only build for repositories whose original excerpts you intend to process in your trusted local Ollama service. It creates both lexical and dense indexes atomically. If embedding fails, the earlier completed index stays intact.
3. Check that Dense vectors shows the returned dimension. Select Semantic or Hybrid. Run the demo queries again. Exact dense rankings and vector dimension depend on the installed model; verify actual results rather than assuming a particular ranking. Hybrid combines lexical and semantic ranks.
4. For production-like local operation keep Ollama listening on localhost only. RepoMind does not use a configurable remote embedding URL and does not send chunks to a paid API. No model installation or download is initiated from the application.

The development environment verified the HTTP contract, dense storage, cosine calculation, rank fusion and error handling with a mock embedding provider. Actual local-model inference was not run here; verify on your computer. All-minilm is a compact general text embedding model, not a specialized code model.

## 6. Mini retrieval benchmark

Keep backend running. From the project root, run:

```powershell
cd "$HOME\Downloads\RepoMind-AI"
py -3.11 .\scripts\phase7_benchmark.py --mode lexical
```

If an embedding index has been built successfully, run:

```powershell
py -3.11 .\scripts\phase7_benchmark.py --mode semantic
py -3.11 .\scripts\phase7_benchmark.py --mode hybrid
```

To save results add `--output benchmark-lexical.json`. If multiple imports have the same demo name, specify `--repo-id N` using the desired repository ID.

For the imported demo, lexical Hit Rate@5 = 1.0 and MRR@5 = 1.0 were verified for the five hand-written queries; every labeled target file ranked first. These are smoke-test results with one known target per query, not general accuracy or a research benchmark claim. Timing varies by machine. The benchmark does not establish semantic quality.

## Method, APIs and limits

- GET /api/repositories/{repo_id}/search-index: current index status (ready false before build).
- POST /api/repositories/{repo_id}/search-index with {"with_embeddings":false} or true: rebuild index.
- GET /api/search/embedding-status: explicitly check localhost Ollama model availability.
- POST /api/repositories/{repo_id}/search with {"query":"password reset token expiry","mode":"lexical","limit":10,"language":null,"path_prefix":null}. The path_prefix field is a case-insensitive path substring filter. Supported modes are lexical, semantic, hybrid. Max query length 500, max returned results 30.
- BM25 uses identifier splitting, term frequency, and doubled path/symbol term contributions. Chunks use up to 24 source lines or 1,400 characters, with up to 4 lines overlap and approximate indexed symbol boundaries. Very long lines are excerpted to 400 characters plus an ellipsis. Source file content already excluded during the repository import (e.g. README.md) is not searched.
- Dense mode calls POST http://127.0.0.1:11434/api/embed with the fixed local model, batches of up to 16, explicit truncation to model context, and validates batch size, dimension and numerical values. Normalized vectors are saved as float32 and scored by cosine similarity. The model digest must match at query time; a model change requires rebuilding. Text may be truncated at model context length even if the chunk is longer.
- Hybrid ranks with reciprocal rank fusion (constant 60); scores from different modes are not comparable probabilities. Semantic search returns ranked similarities, not a guaranteed match. No generated answer in this phase.
- File content and index are scoped to repository snapshot. Refresh/replace/delete cascades index deletion and requires rebuilding. Index generation is bounded to 3,000 chunks; dense builds to 1,000 chunks. Builds run synchronously with a coarse between-batch time budget of 240 seconds, so a slow last request can extend that. A failed dense build leaves prior successful state intact.
- Source excerpts, term counts and vectors are stored in local SQLite. This phase does not redact or encrypt source, and JSON search exports include original excerpts. Do not import live credentials or sensitive repositories without authorization. Ollama requests are local-only, proxy and redirects disabled; trust your local service and model. No imported code execution, no automatic network download.

Official links:
https://ollama.com/library/all-minilm
https://docs.ollama.com/capabilities/embeddings

Next: Phase 8 RAG assistant with source-cited answers and explicit local generation setup. Phase 9 trained impact prediction and Phase 10 broader evaluation remain pending.
