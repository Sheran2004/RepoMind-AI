# RepoMind AI v1.1 Cloud Demo (Phase 12A)

This overlay is for the existing v1.0.0 release. The original main branch and v1.0.0 tag are not changed. The hosted application is a temporary, limited demo, not a multi-user production SaaS or a replacement for the full local app.

## What is included

- Separate ASGI entry point `app.cloud_main:create_app` and opt-in Vite cloud bundle.
- Anonymous temporary guest workspace with a random HttpOnly, SameSite=Strict cookie, and Secure cookies for HTTPS. There is no account login or saved user history.
- Separate temporary SQLite database per workspace, deleted after ending or expiring (cleanup runs periodically), or on graceful server shutdown. Workspaces cannot survive restarts or free-host sleep; abrupt stops can leave temporary files until the host discards the container.
- Public GitHub default-branch imports and a bundled synthetic sample. No uploaded archives, refresh, private repo access, or arbitrary outbound URL requests. No project source is executed and dependencies are not installed.
- Repository browser, architecture, impact analysis, experimental ML risk scores, technical debt, static security candidates, BM25 search, evidence-only assistant, synthetic research and report export.
- No Ollama, dense vectors, generative assistant, observed outcomes or persistent account history in the online edition. Those features remain in the local v1.0.0 version.
- Two repositories per workspace; 30-minute absolute session; maximum eight simultaneous guest workspaces; a 3 MiB compressed archive, 6 MiB expanded archive, 400 entries, 2 MiB indexed source, 25,000 lines; 16 KiB JSON body; workspace database cap of 24 MiB, plus temporary journal overhead. Rate and concurrent-operation limits may return HTTP 429. These are demo capacity policies, not load-tested throughput guarantees.
- Static security signals are not confirmed vulnerabilities. ML experiments remain synthetic. Do not import code containing secrets. Public source and excerpts remain visible within a workspace and exports.

## 1. Prepare a separate Windows checkout

Download the Phase 12 upgrade ZIP to Downloads. In PowerShell:

```powershell
cd "$HOME\Downloads\RepoMind-AI"
git status --short
git worktree add -b cloud-demo "$HOME\Downloads\RepoMind-AI-Cloud" main
Expand-Archive -Path "$HOME\Downloads\RepoMind-AI-Phase12-Cloud-Upgrade.zip" -DestinationPath "$HOME\Downloads\RepoMind-AI-Cloud" -Force
cd "$HOME\Downloads\RepoMind-AI-Cloud"
git status --short
```

If the worktree or branch already exists, stop and inspect it before extracting. Do not extract into the original v1.0 directory. The worktree's dependency installations and build are separate.

## 2. Install developer dependencies and run tests

Only the developer needs these installations; visitors use an HTTPS URL in their browser.

```powershell
py -3.11 -m venv backend\venv
& .\backend\venv\Scripts\python.exe -m pip install -r .\backend\requirements-cloud.txt
cd backend
& .\venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
cd ..\frontend
npm ci
npm run lint
npm run build
cd ..
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_repomind_cloud.ps1
```

The last command builds with VITE_REPOMIND_CLOUD=1 and runs at http://127.0.0.1:8003. Use that exact address, not localhost or port 5173. In a second terminal:

```powershell
cd "$HOME\Downloads\RepoMind-AI-Cloud"
& .\backend\venv\Scripts\python.exe .\scripts\phase12_cloud_smoke.py
```

Check that all smoke checks pass. Open the preview in normal and incognito browser windows. Start independent workspaces, load the sample in one window, and confirm the other does not see it. Explore all pages, build a lexical index, search, get evidence-only results, export a report, import a small public GitHub repository permitted for testing, and end the workspace. Verify the other window is unaffected. Stop with Ctrl+C.

In the scratch environment, all 138 merged unit tests passed (including the original 127) and all 21 API-only live loopback smoke checks passed. Real GitHub downloads were mocked in tests; Docker build, npm lint/build on the full repository, live browser interaction, real GitHub import and remote hosting are not yet verified.

## 3. Push the reviewed cloud branch only

After the checks:

```powershell
git status --short
git diff --check
git add .
git diff --cached --stat
git commit -m "Add isolated hosted RepoMind cloud demo"
git push -u origin cloud-demo
```

Avoid committing local databases, venvs, node_modules, secrets or private source.

## 4. Create a limited Render web service

At https://dashboard.render.com/ select New Web Service, connect the existing GitHub repository, choose branch cloud-demo, Docker runtime, Dockerfile at the repo root, and Free instance if available. The default Docker command runs the distinct cloud app (one worker, platform PORT). It uses RENDER_EXTERNAL_URL if present; otherwise set REPOMIND_PUBLIC_ORIGIN to the exact HTTPS origin assigned to the service, with no path. Do not set REPOMIND_CLOUD_DEV in public hosting. Set the health check path to /api/health. Do not deploy app.main:app, enable persistent disks, add a database, multiple workers or paid resources for this demo.

Run the smoke script with --base-url https://YOUR_ACTUAL_RENDER_HOST after deployment, then manually repeat the browser checks. Never share the URL as a finished public service until these pass. Free service availability and usage limits are provider-dependent; sleep, cold starts, restarts and capacity errors occur. Documentation: https://render.com/docs/free and https://render.com/docs/docker.

## 5. Before production

This is an anonymous public-source demonstration, not a security certification. Before unrestricted usage, perform memory/CPU stress tests, adversarial repository tests and dependency/security review; add stronger abuse controls, monitored resource limits, process-level scan isolation, account authentication, authorized persistent storage and data-deletion controls if those features are needed. A hosted LLM/embedding provider would require separate budget, consent and quotas. No external inference is called by this edition.
