$ErrorActionPreference = "Stop"
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 5
    Write-Host "Backend Status: $($resp.status)" -ForegroundColor Green
    Write-Host "Model Loaded:   $($resp.model_loaded)" -ForegroundColor Green
    Write-Host "Model Name:     $($resp.model_name)"
    Write-Host "Model Version:  $($resp.model_version)"
    Write-Host "App Version:    $($resp.app_version)"
} catch {
    Write-Host "Backend is NOT reachable at http://127.0.0.1:8000/api/health" -ForegroundColor Red
    Write-Host $_.Exception.Message
    exit 1
}
