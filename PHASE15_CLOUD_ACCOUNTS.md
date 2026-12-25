# Phase 15: RepoMind AI v1.4.0 candidate

The cloud edition adds browser semantic/hybrid Code Search and opt-in Supabase account snapshot storage. It retains public-source-only analysis, temporary guest workspaces, and independently gated synthetic-sample Gemini beta. No subscription, extra model API key or automatic paid fallback is added. The full local `main` branch remains unchanged.

## Install and test locally (Windows)

Extract the upgrade over the existing `cloud-ai-beta` checkout, based on commit `57ea43a`. Stop old port 8003 preview using Ctrl+C first. Do not overwrite the full local edition.

```powershell
cd "$HOME\Downloads\RepoMind-AI-Cloud"
Push-Location frontend
$env:ONNXRUNTIME_NODE_INSTALL = "skip"
npm ci --no-audit --no-fund
npm run lint
Pop-Location
Push-Location backend
& .\venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
Pop-Location
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind_cloud.ps1
```

In a second PowerShell from the root run `& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py`. Expect 174 unit/API tests and 33 HTTP checks. Run Code Search → Load sample → Build lexical index → Build browser embeddings (requires on-demand network model download). Try `How is the shopping cart total calculated?` in semantic and hybrid modes. Browser models require a compatible device, WebAssembly and enough RAM; lexical mode remains available if download/inference fails. Model `Xenova/all-MiniLM-L6-v2` uses q8 ONNX pinned revision `751bff37182d3f1213fa05d7196b954e230abad9`, licensed Apache-2.0; Transformers.js is pinned in the npm lockfile. The first run downloads about 22 MiB of model weights plus 26 MiB of runtime before compression. Code/query stay in the browser worker; the hybrid lexical request still goes to the same-origin RepoMind backend. No embedding API uses the source.

## Enable account storage (no new credentials)

1. Open the **existing** Supabase project's SQL Editor, create a new query, paste the entire `supabase/phase15_account_storage.sql` and Run. The migration creates a private table and service-role-only RPC; it does not change the old Gemini quota rows or Auth settings. No need to expose the schema or grant anon access. Inspect errors before proceeding; don't drop rows to resolve a failure.
2. In Render Environment add `REPOMIND_ACCOUNTS_ENABLED=1` and `REPOMIND_SIGNUP_ENABLED=0`. Keep existing `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` and Gemini environment settings. Never add keys to Git or frontend; never reveal them. The new feature requires the modern key pair. Deploy the updated branch only after the SQL migration succeeds. If testing locally instead, set those flags in the terminal that already has the modern keys.
3. Start a **fresh empty** workspace, click Cloud account and sign in using your own existing confirmed Supabase email/password (not a Gemini key). Import the sample and Save to account; End workspace, start another, sign in again, and Restore. Check Delete cloud copy. Test another confirmed account cannot see the first account's copy. Account login is independent of Gemini eligibility/allowlist.
4. Keep public registration disabled until you configure verified email confirmation and an appropriate email delivery provider. Supabase default email delivery is restricted to project team addresses. Supabase's free plan supports custom SMTP, but email-provider limits and domain verification may apply. If you choose to enable sign-up, configure Supabase Auth Site URL and allowed redirect origin to your real HTTPS app URL, keep Confirm email ON, configure SMTP or Send Email hook, verify actual confirmation with a test email, and only then enable both Supabase signups and `REPOMIND_SIGNUP_ENABLED=1`. Do not disable email confirmation or share the administrator password. See https://supabase.com/docs/guides/auth/auth-smtp .

## Design and limitations

- Explicit account-saved portable indexed source snapshots (not an original ZIP, report history, vector store or database backup). Restore rescans the copied source into a fresh temporary repository; reports and vectors are rebuilt. No new persistent server data for guests. No private or secret source.
- Two account copies, 3 MiB per copy, global 32 copies and 48 MiB raw ZIP budget. The SQL lock makes the global save cap atomic. Supabase storage is persistent but free-tier quotas, pauses and lack of automatic backups apply. Export important source before deleting. Account deletion cascades saved snapshots.
- Confirmed individual storage accounts authenticated by Supabase, protected operations reverify identity. Tokens are server-side in the temporary session only. Sign out by ending workspace; start a fresh session before switching accounts. Browser copies are separate and not deleted by sign-out. A user can explicitly delete account copies individually. No password reset UI in this release; operator manages recovery.
- MiniLM semantic and hybrid Code Search are browser-only, capped at 256 chunks; hybrid uses dense rank plus top 30 BM25 hits. Browser vector index is held in the page, not persisted in pgvector. AI Assistant still offers lexical evidence and invited synthetic-sample Gemini only. Hosted Ollama/optional browser LLM generation, cross-device report history, persistent vector database and observed research registry are not implemented here.

## Verification and rollback

Development: all 174 backend tests, 33 local HTTP checks and frontend lint/cloud build passed. PostgreSQL-compatible local execution of SQL tested roles, UID isolation, unconfirmed account rejection, two-copy cap and cascade deletion using synthetic accounts. Chromium exercised actual model inference and both ranking modes with downloaded pinned model files supplied through a local test fixture; no production CDN/browser or live Supabase credentials were tested. On Render check header v1.4.0 and run:

```powershell
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py --base-url "https://repomind-ai-46gi.onrender.com"
```

Verify 33 checks, then complete the two-account test, normal hosted browser inference and one permitted Gemini test if quota permits. If storage fails, disable `REPOMIND_ACCOUNTS_ENABLED`, leave saved rows alone, and redeploy; guests remain functional. If the build or guest functionality fails, roll back using Render Deploys to v1.3.0 `57ea43a`; do not delete the old Supabase quota or saved source rows.
