$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path "$PSScriptRoot\.."
Set-Location $RepoRoot
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    throw "Virtual environment not found at $PythonExe. Create .venv and install requirements-web.txt first."
}
Write-Host "Starting BugSentinel AI FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
& $PythonExe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
