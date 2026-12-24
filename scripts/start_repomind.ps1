param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Frontend = Join-Path $Root 'frontend'
$Backend = Join-Path $Root 'backend'
$Python = $null
$PythonArgs = @()
foreach ($candidate in @(
    (Join-Path $Backend 'venv\Scripts\python.exe'),
    (Join-Path $Backend '.venv\Scripts\python.exe'),
    (Join-Path $Root 'venv\Scripts\python.exe'),
    (Join-Path $Root '.venv\Scripts\python.exe')
)) {
    if (Test-Path $candidate) { $Python = $candidate; break }
}
if (-not $Python) {
    if ($env:VIRTUAL_ENV) {
        $candidate = Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe'
        if (Test-Path $candidate) { $Python = $candidate }
    }
}
if (-not $Python) {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $Python = 'py.exe'
        $PythonArgs = @('-3.11')
    } else { throw 'Python venv not found. Activate your existing RepoMind backend venv.' }
}
Push-Location $Backend
try {
    & $Python @PythonArgs -c 'import fastapi, uvicorn, httpx, multipart, sqlalchemy; import app.main'
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependencies are missing from the selected Python environment.' }
} finally { Pop-Location }
if (-not $SkipBuild) {
    if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) {
        throw 'Frontend dependencies are missing. Run npm install inside frontend first.'
    }
    Push-Location $Frontend
    try {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed. Fix the npm build errors before deployment.' }
    } finally { Pop-Location }
}
if (-not (Test-Path (Join-Path $Frontend 'dist\index.html'))) {
    throw 'Frontend build missing. Run this script without -SkipBuild.'
}
Write-Host ''
Write-Host 'RepoMind AI v1.0 local release'
Write-Host 'Open http://127.0.0.1:8002 after startup. Press Ctrl+C to stop.'
Write-Host 'Ollama is optional for semantic retrieval and AI generation.'
Write-Host 'Single-user loopback only. Do not expose this server publicly.'
Push-Location $Backend
try {
    & $Python @PythonArgs -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --workers 1
    if ($LASTEXITCODE -ne 0) { throw 'Backend exited. Check the error above and whether port 8002 is already in use.' }
} finally { Pop-Location }
