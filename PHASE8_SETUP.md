# RepoMind AI v0.8.0: Local repository RAG assistant

Upgrade for working Phase 7. No Python/npm packages, database migrations or additional model downloads are required if you already have all-minilm and Qwen 2.5 1.5B/3B. RepoMind backend uses port 8002, frontend 5173. PrivateMind on port 8001 is separate.

## Install the upgrade

Stop RepoMind backend/frontend (Ctrl+C). Keep Ollama running. Save the upgrade ZIP to Downloads.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase7-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase8-Upgrade.zip" -DestinationPath "." -Force
```

The overlay replaces app/main.py and App.tsx (route/navigation/version) and adds the assistant API/service, UI and test. Existing repository source snapshots and retrieval indexes remain intact. Compare custom code changes with your backup. No database schema change.

## Backend

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected 78 passing tests: 64 earlier tests and 14 Phase 8 tests. Health: http://127.0.0.1:8002/api/health (version 0.8.0). Swagger: http://127.0.0.1:8002/docs.

## Frontend (separate terminal)

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173 then AI Assistant. This overlay was TSX/CSS syntax-bundled in development with dependencies externalized. Run full npm lint and build on your PC to verify types/dependency integration.

## Test using existing Phase 7 demo

Your Phase 7 demo already has indexes (lexical and dense); no re-import/rebuild necessary.

1. Select RepoMind-Phase7-Search-Demo on AI Assistant.
2. Source index must say Ready. If not, open Code Search and build index first.
3. Click Check local models. Confirm installed Qwen models. If unavailable, start Ollama or check `ollama list`.
4. Choose qwen2.5:1.5b, Hybrid (or Lexical), maximum sources 4.
5. Enter "How long does the password reset token remain valid?" and click Ask AI assistant.
6. Inspect cited S IDs. Expected underlying fact: 15 minutes, supported by search_demo/backend/auth.py; the model's generated answer can differ or abstain. Clicking a citation selects the corresponding source excerpt.
7. Try "How is the shopping cart discount calculated?" and "How is the order confirmation email sent?" Compare claims against code.
8. Choose Lexical and ask "zephyrquartznonexistent". Expected: No matching evidence, no generation.
9. Try Evidence only; that action shows retrieved evidence without running generation. Hybrid/semantic still need local embedding inference.

If the small model produces invalid JSON/citations, generation is withheld and retrieved sources remain visible. Try 3B, a shorter question or fewer sources. A 3B model may be slower/use more memory, particularly on a 4GB GPU and 8GB RAM PC. No exact performance guarantee.

## Optional Phase 8 cross-file demo and benchmark

Import samples/RepoMind-Phase8-RAG-Demo.zip using Import ZIP (do not import the upgrade ZIP). This is synthetic source data, not an executable application. Select it in Code Search, build lexical or dense index, then open AI Assistant. Try:
- How long does the password reset token remain valid?
- How is the shopping cart discount calculated?
- How is the order confirmation email sent?
- During checkout, how is cart total calculated and order confirmation sent?

The final question requires checkout.py plus cart.py and notifications.py for full detail. Compare cited sources to the claims, including the order of calls and numeric formula; do not rely on citation IDs alone.

From project root with backend running:
```powershell
py -3.11 .\scripts\phase8_rag_benchmark.py --mode lexical --evidence-only
py -3.11 .\scripts\phase8_rag_benchmark.py --mode lexical --model qwen2.5:1.5b
```
Use --mode hybrid only after embeddings are built. Add --output .\benchmarks\phase8-rag-local.json to save results (contains generated claims). Benchmark automatically selects the Phase 8 demo by name. Use --repo-id if duplicate demos exist. The script reports expected source coverage, manual answer-review hints, times, and a no-hit control. It is not a general answer correctness metric. Generation results depend on the real local model. Tests used a mocked Ollama HTTP transport, not actual Qwen inference.

## API

- GET /api/assistant/status checks local Ollama installed model names.
- POST /api/repositories/{id}/assistant/ask accepts question, retrieval_mode, model, source_count, evidence_only and optional language/path_prefix.
- Returns structured claims, matching source IDs, source line-number metadata, snapshot IDs, metrics and status.
- Calls only loopback Ollama endpoints; no model pulls, tool calls, remote generation endpoint, code execution or database mutations. Questions/answers are not persisted by the assistant; the existing indexed source remains in SQLite.
- Context limit: maximum five source excerpts and a 5,000-character serialized source budget, with initial retrieval of at most 30 chunks and preference for distinct source files.
- Each request independent; no multi-turn conversation memory. Citations validate source IDs only, not whether a source actually entails a claim. Small models can hallucinate, abstain or follow misleading repository text despite defensive prompting. Avoid importing live secrets. Snippets can contain sensitive source; inspect exports before sharing.
