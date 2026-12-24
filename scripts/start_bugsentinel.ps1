$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path "$PSScriptRoot\.."
Set-Location $RepoRoot

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$FrontendNodeModules = Join-Path $RepoRoot "frontend\node_modules"

if (-not (Test-Path $PythonExe)) {
    throw "Python virtual environment not found at $PythonExe. Run: python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt -r requirements-web.txt -e ."
}
if (-not (Test-Path $FrontendNodeModules)) {
    Write-Host "Frontend dependencies missing — installing via npm install..." -ForegroundColor Yellow
    Push-Location (Join-Path $RepoRoot "frontend")
    npm install
    Pop-Location
}

Write-Host "Starting BugSentinel AI FastAPI backend and React web dashboard..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$PSScriptRoot\start_backend.ps1`""
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$PSScriptRoot\start_frontend.ps1`""

Write-Host "Waiting for backend and production ML model to become ready (up to 35s)..." -ForegroundColor Yellow
$ready = $false
for ($i = 0; $i -lt 35; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        if ($resp.status -eq "ok" -and $resp.model_loaded) {
            $ready = $true
            Write-Host "Ready! Model: $($resp.model_name) ($($resp.model_version)) | App v$($resp.app_version)" -ForegroundColor Green
            break
        }
    } catch {
        # Backend still starting
    }
    Start-Sleep -Seconds 1
}

if (-not $ready) {
    Write-Host "Backend did not report ready within 35s. Check the backend terminal window for details." -ForegroundColor Red
}

Start-Sleep -Seconds 2
Start-Process "http://localhost:5173"
Write-Host "Opened http://localhost:5173 in your default browser." -ForegroundColor Cyan
