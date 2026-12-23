$ErrorActionPreference = "Stop"
$FrontendDir = Resolve-Path "$PSScriptRoot\..\frontend"
Set-Location $FrontendDir
if (-not (Test-Path "node_modules")) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Yellow
    npm install
}
Write-Host "Starting BugSentinel AI Web Dashboard on http://localhost:5173 ..." -ForegroundColor Cyan
npm run dev
