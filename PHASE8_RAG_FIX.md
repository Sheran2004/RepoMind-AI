# Phase 8 RAG generation patch

Use with a working RepoMind AI Phase 8 installation. The reported failure was an insufficient-evidence response from both Qwen 1.5B and 3B even though retrieval contained the answer in auth.py.

Changes:
- Clearly instruct the model to interpret literals, arithmetic, return statements and other visible code, not only explicit descriptions in comments.
- Use a claims-only model response schema. The backend derives the API status.
- Retry once with a simpler answer-and-sources JSON format when the first structured response is empty or invalid. Both attempts use exactly the same sources; independently validate the returned references.
- Preserve abstention when evidence is unavailable, and withhold invalid responses. No hardcoded demo answers, automatic citations, forced model answer, code execution, or database change.
- JSON API response remains compatible with the existing frontend; the response method changes to rag-v2.

## Apply

Stop the RepoMind backend with Ctrl+C. The frontend and Ollama may remain running.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-RAG-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app\services\rag_assistant.py, .\backend\tests\test_phase8.py -Destination $backup
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase8-RAG-Fix.zip" -DestinationPath "." -Force

cd backend
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected tests: 81. The patch replaces only the RAG service and its test file. Keep existing repository data and indexes. No package downloads.

## Verify

Refresh UI, select the Phase 8 demo repository, click Check local models, select qwen2.5:3b, Lexical, maximum sources 1, all languages, and no path filter. Ask: How long does the password reset token remain valid?

Expected factual answer: 15 minutes, cited S1 (auth.py), if the model generates a supported answer. Test Hybrid and larger source counts after this basic test. Export JSON to check method rag-v2. Try the checkout question with more sources and test the no-hit control in lexical mode.

Backend tests passed with mocked Ollama responses, including retry and citation validation. Actual local Qwen inference has not been run in the development environment. Factual correctness remains unverified by the backend. If the model still abstains, send the result screenshot; do not treat an abstention as a successful generated answer.
