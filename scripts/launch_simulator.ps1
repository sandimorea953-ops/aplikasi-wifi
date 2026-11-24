<#
.SYNOPSIS
    BiConnect WhatsApp Commerce Simulator - Single-Command Operator Launcher.

.DESCRIPTION
    Launches the fully integrated local staging environment for testing the
    BiConnect WhatsApp commerce engine, CustomerSessionRouter, and Admin Dashboard.

    Guarantees strict isolation from production:
    - Zero live WhatsApp network calls (MOCK provider)
    - Zero live Ruijie voucher creation (MOCK provider)
    - STOP_SALE safety enforcement active
    - Isolated SQLite vault: .private/staging_vault.sqlite

.PARAMETER OpenBrowser
    Automatically opens default browser to http://127.0.0.1:4175 on launch.

.EXAMPLE
    .\scripts\launch_simulator.ps1 -OpenBrowser
#>
param(
    [switch]$OpenBrowser,
    [int]$BackendPort = 8795,
    [int]$FrontendPort = 4175
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir

Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host " BiConnect WhatsApp Commerce Simulator — Single-Command Operator Launcher" -ForegroundColor Cyan
Write-Host "========================================================================" -ForegroundColor Cyan

# 1. Verify Node.js
try {
    $NodeVersion = & node -v
    Write-Host "[OK] Node.js detected: $NodeVersion" -ForegroundColor Green
} catch {
    Write-Host "[ERROR] Node.js is required but was not found in PATH." -ForegroundColor Red
    exit 1
}

# 2. Locate Python Interpreter
$PythonCandidates = @(
    "C:\Users\CYBORG\AppData\Local\antigravity\python\5a1c45aafcb841ee\python.exe",
    "$RepoRoot\backend\.venv\Scripts\python.exe",
    "python.exe"
)

$PythonExe = $null
foreach ($cand in $PythonCandidates) {
    if (Test-Path $cand) {
        $PythonExe = $cand
        break
    }
}

if (-not $PythonExe) {
    try {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($cmd) { $PythonExe = $cmd.Source }
    } catch {}
}

if (-not $PythonExe) {
    Write-Host "[ERROR] Python 3.11+ interpreter could not be located." -ForegroundColor Red
    exit 1
}

Write-Host "[OK] Python interpreter: $PythonExe" -ForegroundColor Green

# 3. Verify Admin Dashboard Build
$DistIndex = Join-Path $RepoRoot "admin-dashboard\dist\index.html"
if (-not (Test-Path $DistIndex)) {
    Write-Host "[INFO] Building Admin Dashboard frontend assets..." -ForegroundColor Yellow
    Push-Location (Join-Path $RepoRoot "admin-dashboard")
    try {
        & npm run build
    } finally {
        Pop-Location
    }
}
Write-Host "[OK] Frontend build verified." -ForegroundColor Green

# 4. Verify Staging Vault Directory
$PrivateDir = Join-Path $RepoRoot ".private"
if (-not (Test-Path $PrivateDir)) {
    New-Item -ItemType Directory -Path $PrivateDir -Force | Out-Null
}

# 5. Set Environment Variables
$env:PYTHONPATH = "$RepoRoot\backend;$RepoRoot\backend\app;$RepoRoot\backend\.venv\Lib\site-packages"
$env:BICONNECT_ENVIRONMENT = "development"
$env:BICONNECT_ADMIN_ENABLED = "true"
$env:BICONNECT_ADMIN_SIMULATOR_ENABLED = "true"
$env:BICONNECT_ADMIN_BACKEND = "http://127.0.0.1:$BackendPort"
$env:BICONNECT_SIMULATOR_DB_PATH = "$PrivateDir\staging_vault.sqlite"
$env:BICONNECT_STOP_SALE_ENABLED = "true"
$env:BICONNECT_AUTO_REPLENISHMENT_ENABLED = "false"
$env:BICONNECT_LIVE_WRITES_DISABLED = "true"
$env:BICONNECT_API_CO_ID_MODE = "MOCK"
$env:BICONNECT_RUIJIE_MODE = "mock"
$env:BICONNECT_DOKU_MODE = "sandbox"

Write-Host "`nReady to launch BiConnect Staging Simulator Stack." -ForegroundColor Yellow
Write-Host "Local Dashboard URL:  http://127.0.0.1:$FrontendPort" -ForegroundColor White
Write-Host "Backend API Origin:   http://127.0.0.1:$BackendPort" -ForegroundColor White
Write-Host "Admin Username:       administrator" -ForegroundColor White
Write-Host "Admin Credentials:    Loaded from .private\staging_admin_credentials.json" -ForegroundColor White
Write-Host "Press Ctrl+C to terminate both servers at any time.`n" -ForegroundColor DarkGray

if ($OpenBrowser) {
    Start-Sleep -Seconds 2
    Start-Process "http://127.0.0.1:$FrontendPort"
}

$RunnerScript = Join-Path $RepoRoot "backend\scripts\run_simulator.py"
& $PythonExe $RunnerScript --backend-port $BackendPort --frontend-port $FrontendPort
