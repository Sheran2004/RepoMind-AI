$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\venv\Scripts\python.exe"
if (!(Test-Path $python)) { throw "Create backend\venv and install backend\requirements-cloud.txt first." }
$oldFlag = $env:VITE_REPOMIND_CLOUD
$oldDev = $env:REPOMIND_CLOUD_DEV
$oldOrigin = $env:REPOMIND_PUBLIC_ORIGIN
Push-Location $root
try {
    $env:VITE_REPOMIND_CLOUD = "1"
    Push-Location frontend
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
    } finally { Pop-Location }
    $env:REPOMIND_CLOUD_DEV = "1"
    $env:REPOMIND_PUBLIC_ORIGIN = "http://127.0.0.1:8003"
    Write-Host "RepoMind Cloud demo preview: http://127.0.0.1:8003"
    Push-Location backend
    try {
        & $python -m uvicorn app.cloud_main:create_app --factory --host 127.0.0.1 --port 8003 --workers 1 --limit-concurrency 16 --timeout-keep-alive 5 --no-access-log --no-proxy-headers
        if ($LASTEXITCODE -ne 0) { throw "Cloud preview failed." }
    } finally { Pop-Location }
} finally {
    $env:VITE_REPOMIND_CLOUD = $oldFlag
    $env:REPOMIND_CLOUD_DEV = $oldDev
    $env:REPOMIND_PUBLIC_ORIGIN = $oldOrigin
    Pop-Location
}
