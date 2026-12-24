# RepoMind AI v0.6.0: Security Review Engine

Upgrade for a working Phase 5 installation. RepoMind backend on 8002, frontend on 5173. PrivateMind on 8001 is separate. No new Python/npm dependencies; Python 3.11 or newer is required for built-in TOML parsing.

## Install

Stop both RepoMind servers using Ctrl+C, then download the upgrade ZIP into Downloads.

```powershell
cd "$HOME\Downloads\RepoMind-AI"
$backup = "$HOME\Downloads\RepoMind-AI-Phase5-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\backend\app, .\backend\tests, .\frontend\src -Destination $backup -Recurse
if (Test-Path .\storage\repomind.db) { Copy-Item .\storage\repomind.db "$backup\repomind.db" }
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase6-Upgrade.zip" -DestinationPath "." -Force
```

This overlay adds the security service and route, SecurityPage.tsx and its stylesheet. It updates App.tsx, main.py and regression tests for the new version. Phase 5 styles are reused without alteration. The database schema, indexed repositories, npm manifests, venv and existing architecture/impact/debt module files are unchanged. Compare custom local modifications to App.tsx or main.py with your backup.

## Backend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\backend"
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_phase*.py" -v
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8002
```

Expected 49 tests pass (37 prior regression tests and 12 new security tests). Health: http://127.0.0.1:8002/api/health -> version 0.6.0. Swagger: http://127.0.0.1:8002/docs.

## Frontend terminal

```powershell
cd "$HOME\Downloads\RepoMind-AI\frontend"
npm run lint
npm run build
npm run dev
```

Open http://localhost:5173. If lint or build fails, capture the error. This implementation was backend-tested and TSX syntax-bundled with external UI libraries. Full npm type checking, lint and browser tests still need to be run on your Windows laptop.

## Test the included demo

1. Click Import ZIP and select `samples\RepoMind-Phase6-Security-Demo.zip` within the RepoMind-AI project. Do not upload the upgrade archive or install/run the synthetic demo code.
2. Open Security, choose RepoMind-Phase6-Security-Demo, and click Run security scan.
3. The following results were verified against the actual repository import and security endpoint.

| Metric | Expected |
|---|---:|
| Indexed files | 8 (5 source files + 3 manifests) |
| Python parsed | 3 |
| JS/TS scanned | 2 |
| Supported manifests | 3 |
| Review candidates | 12 |
| High priority | 9 |
| Medium priority | 3 |
| Secret candidates | 3 (fake text and marker only) |
| Files flagged | 3 |
| Dependency declarations | 8 |
| Exact declarations | 3 |
| Range / flexible declarations | 4 |
| Other / withheld declarations | 1 |
| CVE status | Not checked |

4. Filter Secrets and inspect a finding. File/line and generic evidence should be shown, not the original literal value. Inspect a Python evaluation or SQL candidate and compare the generic recommendation.
5. Open Dependency inventory and filter npm or PyPI. The demo internal direct URL is represented as withheld/unsupported rather than its URL. This tab is not an advisory scanner.
6. Export JSON, Findings CSV and Inventory CSV. The security report intentionally excludes code snippets, literal credential values and unsupported dependency URL strings; paths and names are retained for review. Check that earlier Phase 3, 4 and 5 demos still work through navigation.
7. The demo includes fake credential-like values and one private key header marker only; there is no real key. The fixture exists only to scan, not execute. Dependencies are illustrative, not recommendations to install those versions.

## API and methods

GET /api/repositories/{repo_id}/security returns a fresh report from the indexed snapshot. Missing repository -> 404. Legacy unindexed repository -> 409. The API performs no code execution, installs, credentials validation, external service calls or DB writes.

- Python AST flags explicit dynamic execution, shell arguments, pickle-compatible deserialization, unsafe/unrecognized YAML loader, TLS bypass, MD5/SHA1 calls, direct constructed SQL arguments, and credential-like names assigned literal strings. Import aliases are approximated; scope shadowing, types and taint flow are not resolved.
- JavaScript/TypeScript checks lightweight lexical patterns for raw HTML insertion, dynamic evaluation, selected shell execution-style calls, TLS options and credential-like literal assignments. The heuristic is not a full parser.
- A private-key-header marker scan is run over indexed text. Other source languages do not receive deep analysis. Secret candidates are not validated credentials.
- Report priority is a fixed triage category, not CVSS or a confirmed vulnerability.
- Direct dependency declarations in package.json, requirements.txt and PEP 621 pyproject.toml are inventoried. Exact pins are declarations only, not proof of installed versions. No lockfiles, transitive dependencies, OSV/CVE matching or license audit. Unsupported version strings/URLs are withheld; omitted malformed declarations are counted where recognized.
- Scan caps: 256 KiB for Python AST and JS/TS heuristics, 20,000 generated findings/declarations each, 5,000 declarations per supported manifest, 3,000 returned findings/declarations each, 100 warning messages. Existing import limits and excluded paths also apply.
- Original indexed files are still stored as source text in local SQLite and remain available in the Repository viewer. This phase does not encrypt or globally redact existing source data. Avoid importing real secrets, credential files, or unauthorized repositories. A zero-finding report does not establish security.

Reference material for reviewing the corresponding rule families:
- Python subprocess security considerations: https://docs.python.org/3/library/subprocess.html#security-considerations
- OWASP SQL Injection Prevention: https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html

## Next phase

Phase 7: code chunking, embeddings, repository-aware semantic search and retrieval evaluation; Phase 8: grounded AI assistant. Security advisory integration can be added separately with resolved versions, a maintained advisory source and explicit network/data handling.
