# RepoMind AI v1.2.1 — Supabase API key compatibility and beta polish

Incremental patch for the existing Phase 13A candidate inside RepoMind-AI-Cloud, on branch cloud-ai-beta.
This patch does not change the existing local v1.0 release, live cloud-demo branch, SQL quota schema, user allowlist, free-policy restrictions, or guest features. No database reset is required.

## Changes
- New Supabase publishable and secret API keys are supported as a complete pair. The secret key is sent to the PostgREST quota RPC using the apikey header, not as an opaque bearer JWT. Supabase Auth continues to send the signed-in user's JWT as Authorization and the publishable key as apikey. A partial or wrongly typed modern pair disables the beta instead of falling back to a legacy key. An existing complete legacy JWT pair remains supported when neither new variable is set.
- Invalid or revoked accounts clear the beta sign-in; temporary account-verification failures remain fail-closed and do not consume a Gemini attempt. Only a safe error category or HTTP status is logged, never credentials or error bodies. No retries of generation or quota reservations.
- Distinguishes the one-minute global cooldown from the daily quota limit, using the already-existing database function's reason field.
- Fixes the oversized checkbox styling, aligns labels, widens the preset question, and makes the sign-in fields responsive.
- Version 1.2.1, with backward-compatible smoke check.

## 1. Apply the patch
Stop the old local cloud server with Ctrl+C in its terminal. Keep that terminal open if it has the existing Gemini key and confirmed beta environment variables. This ends temporary workspaces (export important reports first).
Download the ZIP to Downloads. In PowerShell, confirm the branch is cloud-ai-beta before extracting:
```powershell
cd "$HOME\Downloads\RepoMind-AI-Cloud"
git branch --show-current
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase13B-Key-Migration.zip" -DestinationPath "$HOME\Downloads\RepoMind-AI-Cloud" -Force
git diff --check
cd backend
& .\venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
cd ..\frontend
npm run lint
npm run build
cd ..
```
Expect 158 backend tests. Stop if tests, lint, or build fail. The full frontend build and lint must be done on your machine (the scratch test tree lacks the installed app frontend dependencies).

## 2. Obtain the two modern Supabase keys
In the same existing Supabase project, Settings → API Keys, use the existing publishable key (sb_publishable_...) and secret key (sb_secret_...). Do not reveal the secret in screenshots, chat, Git, frontend, or terminal output. The legacy keys need not be revoked yet. Official migration reference: https://supabase.com/docs/guides/getting-started/migrating-to-new-api-keys

Set SUPABASE_PUBLISHABLE_KEY and SUPABASE_SECRET_KEY in the same private PowerShell session that has GEMINI_API_KEY and the earlier configuration. Use secure local entry if possible; alternatively, use the temporary Notepad method outside the project and delete the plaintext file immediately after loading:
```powershell
notepad "$env:TEMP\repomind-supabase-modern.txt"
```
In Notepad, paste the publishable key alone on the first line and secret key alone on the second line, save and close. Then:
```powershell
$keys = @(Get-Content "$env:TEMP\repomind-supabase-modern.txt")
if ($keys.Count -ne 2 -or $keys[0].Trim() -notmatch '^sb_publishable_[A-Za-z0-9_-]+$' -or $keys[1].Trim() -notmatch '^sb_secret_[A-Za-z0-9_-]+$') {
    Remove-Variable keys
    Remove-Item "$env:TEMP\repomind-supabase-modern.txt" -Force
    throw "Wrong key format or line count. Re-enter both keys."
}
$env:SUPABASE_PUBLISHABLE_KEY = $keys[0].Trim()
$env:SUPABASE_SECRET_KEY = $keys[1].Trim()
Remove-Variable keys
Remove-Item "$env:TEMP\repomind-supabase-modern.txt" -Force
Remove-Item Env:SUPABASE_ANON_KEY, Env:SUPABASE_SERVICE_ROLE_KEY -ErrorAction SilentlyContinue
Write-Host "Modern publishable loaded: $([bool]$env:SUPABASE_PUBLISHABLE_KEY)"
Write-Host "Modern secret loaded: $([bool]$env:SUPABASE_SECRET_KEY)"
Write-Host "Gemini loaded: $([bool]$env:GEMINI_API_KEY)"
```
If other environment variables were lost, re-enter them according to the Phase13A guide, except use the new key names above, and only enable flags if the operator confirms Free tier, no billing and the eligibility restrictions. Do not change quotas to bypass a previous limit.

## 3. Local smoke and real integration
Launch with the existing script:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind_cloud.ps1
```
Check http://127.0.0.1:8003 and API health version 1.2.1. In another terminal, from the repo root, run:
```powershell
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py
```
Expect 23/23 synthetic smoke checks, no real Gemini calls. Open the beta, start a fresh workspace, import the built-in sample, build lexical index, sign in, consent and choose a preset. Login verifies the publishable key. If your daily attempts are already exhausted, wait at least 60 seconds; an application daily-quota denial verifies that the new secret key can call the quota RPC. Check that the existing quota remains 3 (no reset from migration). After the natural daily reset, one new permitted sample call verifies end-to-end generation and the persisted next-day quota. Test a second immediate attempt for explicit cooldown, and inspect the citation. Do not raise or reset application limits just for testing.

## 4. Deployment gate
Do not push the candidate or switch the existing Render service until the owner's local lint/build, full smoke and live modern-key checks pass. Confirm free status and eligible invited accounts before hosting; don't disclose private code or account data to the free AI provider. Hosted beta still has temporary sessions, synthetic-sample-only generation, preset questions, no embeddings or ZIP uploads. New keys are not a paid feature. Render remains free-tier and may sleep. The Beta can be disabled independently of guest features.
