# Phase 14: Free cloud repository lifecycle (v1.3.0)

This update adds bounded public ZIP import, ZIP replacement, GitHub refresh, indexed source ZIP export and optional device-local browser saved copies. It does not add a new external service, billing, credentials or database migration. Existing Gemini allowlist, eligibility, source restrictions and daily quota remain unchanged.

## Privacy and scope

- Public source with permission only. No private/confidential repositories or live secrets.
- Browser copies are explicit, unencrypted, scoped to the website origin and device, and limited to 2 copies (3 MiB each). Browser storage can be cleared/evicted. Copies do not expire automatically when the server session ends; delete them via Saved copies.
- The export includes indexed text and manifests only, not original ZIP bytes, skipped files, original GitHub provenance, account data, database, reports or observations. Restore is a new ZIP scan, with a new repository ID.
- Guest sessions retain the existing 30-minute TTL, capacity limits, separate DBs, same-origin checks, and no source execution. ZIP bodies must be raw application/zip, bounded by actual bytes and explicit consent. Import and refresh attempts share the existing global limit.
- Dense semantic/hybrid search, general external AI generation, cross-device repository persistence and observed research registry remain outside the free cloud candidate. No claim of complete local parity.

## Test

Use the current cloud branch with the existing Python venv and npm dependencies.

```powershell
cd "$HOME\Downloads\RepoMind-AI-Cloud"
Push-Location backend
& .\venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
Pop-Location
Push-Location frontend
npm run lint
npm run build
Pop-Location
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind_cloud.ps1
```

In another terminal, run:

```powershell
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py
```

Expected: 164 backend tests and 29 smoke checks for v1.3.0. Test a public sample ZIP, Save to browser, End workspace, start a new workspace, Saved copies, Restore ZIP, and Delete saved copy.

## Deploy

Retain Render Free + Docker and the existing environment variables. No schema migration or API key change is required. Confirm the service uses the intended candidate commit and that the version is v1.3.0, then run the hosted smoke:

```powershell
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py --base-url "https://repomind-ai-46gi.onrender.com"
```

Finish with a permitted invited sample-only Gemini answer if daily quota is available. Test public guest features without a beta login. Do not raise the quota to accelerate testing. If the hosted version fails, revert to the previously working v1.2.1 deploy (commit 98f421a) through Render's deployment history. Do not delete the Supabase quota rows.
