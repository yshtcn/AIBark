# AIBark Server - Local Run (PowerShell)
#
# Usage:
#   .\run.ps1                    # Default: port 8000, auto-reload
#   .\run.ps1 -Port 9000         # Custom port
#   .\run.ps1 -NoReload          # Disable auto-reload (production-like)
#   .\run.ps1 -ConfigDir C:\cfg  # Custom config directory
#   .\run.ps1 -DataDir C:\data   # Custom data directory

param(
    [int]$Port = 8000,
    [string]$Host = "0.0.0.0",
    [string]$ConfigDir = "",
    [string]$DataDir = "",
    [switch]$NoReload
)

$ErrorActionPreference = "Continue"

Write-Host "`n============================================" -ForegroundColor Green
Write-Host "  AIBark Server - Local Run" -ForegroundColor Green
Write-Host "============================================`n" -ForegroundColor Green

# Check Python
$pyVersion = python --version 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "Python not found. Please install Python 3.12+" -ForegroundColor Red
    exit 1
}
Write-Host "[INFO] $pyVersion" -ForegroundColor Cyan

# Install dependencies
Write-Host "`n[INFO] Installing dependencies..." -ForegroundColor Cyan
pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Dependency install failed" -ForegroundColor Red
    exit 1
}

# Set environment variables
if ($ConfigDir) {
    $env:AIBARK_CONFIG_DIR = $ConfigDir
    Write-Host "[INFO] Config dir: $ConfigDir" -ForegroundColor Yellow
} else {
    Write-Host "[INFO] Config dir: ./config (default)" -ForegroundColor Yellow
}

if ($DataDir) {
    $env:AIBARK_DATA_DIR = $DataDir
    Write-Host "[INFO] Data dir: $DataDir" -ForegroundColor Yellow
} else {
    Write-Host "[INFO] Data dir: ./data (default)" -ForegroundColor Yellow
}

# Start server
Write-Host "`n[INFO] Starting AIBark server on http://${Host}:${Port}" -ForegroundColor Green
Write-Host "[INFO] Press Ctrl+C to stop`n" -ForegroundColor Gray

$uvicornArgs = @("main:app", "--host", $Host, "--port", $Port)
if (-not $NoReload.IsPresent) {
    $uvicornArgs += "--reload"
    Write-Host "[INFO] Auto-reload enabled (dev mode)" -ForegroundColor Yellow
}

python -m uvicorn @uvicornArgs
