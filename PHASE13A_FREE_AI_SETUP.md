# Phase 13A: invited Gemini beta (v1.2 cloud)
This is an incremental upgrade to the existing Phase 12 cloud-demo branch, not a full cloud SaaS. Leave the current Render service on cloud-demo while testing. Local v1.0 remains unchanged. All static guest features keep working with no keys or database. No real account, provider usage or integration has been validated yet.

**Scope:** only the unchanged synthetic Integration Demo and four fixed questions can go to Gemini. Arbitrary public/private repositories, prompts, user details and credentials are not forwarded to Gemini. The beta requires an email-confirmed Supabase account, server-managed UUID allowlist, eligibility confirmation and explicit consent. It is for individually approved adult professional developers in eligible free-service regions only. Do not advertise unrestricted AI access. Free Google API terms prohibit sensitive, personal, or confidential inputs and exclude making unpaid API clients available to users in the EEA, UK or Switzerland. Account eligibility and location must be checked by the operator before approving a user and on access; the checkbox is not independent geographical verification. Disable the beta if these restrictions cannot be met. See https://ai.google.dev/gemini-api/terms and https://ai.google.dev/gemini-api/docs/available-regions.

## 1. Local candidate branch first
Download this ZIP to Downloads. In PowerShell:
```powershell
cd "$HOME\Downloads\RepoMind-AI-Cloud"
git status --short
git switch -c cloud-ai-beta
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase13A-Free-AI-Upgrade.zip" -DestinationPath "$HOME\Downloads\RepoMind-AI-Cloud" -Force
& .\backend\venv\Scripts\python.exe -m pip install -r .\backend\requirements-cloud.txt
cd backend
& .\venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
cd ..\frontend
npm run lint
npm run build
cd ..
```
Stop if your worktree is not clean or branch creation fails. Expect 149 total backend tests; no live credentials needed. Check file changes before committing. No push at this stage. The full frontend dependency installation/build and Docker build have not been run in the scratch environment; test them on your machine.

## 2. Set up free provider accounts
1. Visit https://aistudio.google.com/api-keys. Create a dedicated **Free** Gemini project and server API key. Do not turn on billing or share the key. Restrict the key to Gemini API if available. Do not use this project for other software. Check https://aistudio.google.com/rate-limit and confirm gemini-3.1-flash-lite has free RPM, TPM and daily quotas. The model is listed free at https://ai.google.dev/gemini-api/docs/pricing but individual quotas are account-specific and can change.
2. In https://supabase.com/dashboard/new create a dedicated Free project. Use SQL Editor to run the included `supabase/phase13_ai_quota.sql`. It creates a private counter table and a service-role-only atomic quota function. Do not run it against an unrelated production database. SQL has not been run on a real Supabase instance yet.
3. In Authentication settings disable public signup. Under Users, create only your own confirmed email/password account at first, using a strong unique password. Record its UUID. Only manually approve adult eligible developers; do not allow unrestricted registration. Account login applies to AI beta access, not persistent workspace data.
4. Obtain Project URL and the legacy anon and service_role JWT keys in project API settings. The current adapter expects legacy JWT keys; if unavailable, stop and ask for an update. Never place service_role or Gemini keys in frontend files, Git, screenshots or chat.

## 3. Local preview (in one PowerShell only)
Set the environment variables in a private PowerShell window; enter real values locally, not in chat. Prefer prompt-based secret entry to avoid command history:
```powershell
$env:SUPABASE_URL = Read-Host "Supabase project URL"
$env:SUPABASE_ANON_KEY = Read-Host "Supabase anon JWT"
$secure = Read-Host "Supabase service_role JWT" -AsSecureString
$env:SUPABASE_SERVICE_ROLE_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
$secure = Read-Host "Gemini API key" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
Remove-Variable secure
$env:GEMINI_MODEL = "gemini-3.1-flash-lite"
$env:REPOMIND_AI_ALLOWED_USERS = Read-Host "Your confirmed approved Supabase user UUID"
$env:REPOMIND_AI_GLOBAL_DAY = "10"
$env:REPOMIND_AI_USER_DAY = "3"
$env:REPOMIND_AI_FREE_CONFIRMED = "1"
$env:REPOMIND_AI_ENABLED = "1"
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind_cloud.ps1
```
Lower the daily values if your actual provider quota is lower; use 1 to 10 shared, 1 to shared per user. Do not enable if your model is not on the Free tier or the account has paid billing enabled. The flag is an operator assertion, not a provider billing check. Close the terminal after testing to discard its environment.

Open http://127.0.0.1:8003. Start workspace, load bundled sample, build lexical index, open Evidence Assistant. Sign in to Gemini beta and accept the disclosure. Choose cart question and inspect the cited answer. Verify remaining calls in Google AI Studio. A second immediate request should be blocked by the app's durable 60-second gap. End session, start another and sign in again; the daily quota remains (account-based and project-wide). Confirm an incognito guest cannot use AI and an imported GitHub repo cannot send content. Turn the AI flag off and verify static analysis still works. The original Phase 12 smoke script should pass on the candidate version (it still validates the original guest route is blocked for remote generation). For hosted rollout, do not select this branch or add keys in Render until authorized live checks succeed.

## Limits
RepoMind's default beta limits: 3 requests/account/day, 10 across all allowed accounts/day, 1 reservation per rolling 60 seconds globally, 768 maximum output tokens per attempt. Failed attempts also count. All counters stored by Supabase; the daily window is midnight Pacific (13:30 IST in Pacific standard time, 12:30 IST in daylight time). The minute gap is rolling, not a promise about provider RPM. Provider limits may be lower or change, and provider outages may happen. No paid fallback, no automatic retry. AI Studio shows actual quotas; truncation, safety block, missing credentials, exhausted quotas or provider error withhold generated claims. Guest lexical evidence and static analysis remain available. The original 30-minute, two-repo temporary workspace and free Render limits remain. Supabase quota rows do not store source or prompts or answers. Old count rows are pruned on subsequent successful reservations; operators can delete stale records when removing accounts.

## Remaining
Phase 13B: semantic/hybrid embeddings on eligible content, then persistent account workspaces with row-level authorization and safe archive uploads, observed outcome registry, lifecycle/delete controls, further stress and integration testing. The current sample-only beta is intentionally not unrestricted public AI and does not replace local Ollama for private code.
