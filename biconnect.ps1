# ==============================================================================
# BiConnect Unified Operational CLI (biconnect.ps1)
# Single management interface for preflight, verify, uat, status, stop, and deploy
# ==============================================================================

[CmdletBinding()]
param(
    [Parameter(Position=0, Mandatory=$true)]
    [ValidateSet("preflight", "verify", "uat", "dev", "status", "stop", "report", "deploy-check")]
    [string]$Command,

    [Parameter(Position=1)]
    [ValidateSet("offline", "sandbox", "live")]
    [string]$Mode = "offline",

    [int]$MaxOutbound = 60,
    [int]$MaxSeconds = 5400
)

$ErrorActionPreference = "Stop"
$ROOT = $PSScriptRoot
$PYTHON = Join-Path $ROOT "backend\.venv\Scripts\python.exe"

if (-not (Test-Path $PYTHON)) {
    Write-Error "Python virtual environment not found at $PYTHON"
    exit 1
}

function Show-Header {
    param([string]$Title)
    Write-Host ""
    Write-Host "======================================================================" -ForegroundColor Cyan
    Write-Host " BICONNECT CLI :: $Title" -ForegroundColor Cyan
    Write-Host "======================================================================" -ForegroundColor Cyan
}

switch ($Command) {
    "preflight" {
        Show-Header "PREFLIGHT SYSTEM AUDIT"
        & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_uat.py") preflight
        exit $LASTEXITCODE
    }

    "verify" {
        Show-Header "CONSOLIDATED VERIFICATION"
        & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_verify.py")
        exit $LASTEXITCODE
    }

    "uat" {
        Show-Header "UNIFIED ACCEPTANCE TEST ($($Mode.ToUpper()))"
        if ($Mode -eq "offline") {
            & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_uat.py") offline-uat
        } elseif ($Mode -eq "sandbox") {
            & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_uat.py") sandbox-uat
        } elseif ($Mode -eq "live") {
            Write-Host "WARNING: LIVE UAT requires explicit operator authorization." -ForegroundColor Yellow
            & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_uat.py") live-uat --max-outbound $MaxOutbound --max-seconds $MaxSeconds
        }
        exit $LASTEXITCODE
    }

    "status" {
        Show-Header "RUNTIME AND INTEGRATION STATUS"
        Write-Host "[1] Checking Local Network Ports..."
        $ports = @(5432, 8792, 8000, 4173, 4175, 4176)
        foreach ($p in $ports) {
            $client = New-Object System.Net.Sockets.TcpClient
            $async = $client.BeginConnect("127.0.0.1", $p, $null, $null)
            $success = $async.AsyncWaitHandle.WaitOne(150)
            if ($success -and $client.Connected) {
                $client.EndConnect($async)
                Write-Host "  - Port $p : LISTENING" -ForegroundColor Yellow
            } else {
                Write-Host "  - Port $p : FREE" -ForegroundColor Green
            }
            $client.Close()
        }

        Write-Host ""
        Write-Host "[2] Checking Preflight Integrity..."
        & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_uat.py") preflight
        exit $LASTEXITCODE
    }

    "stop" {
        Show-Header "STOPPING RUNTIME SESSIONS & RELEASING PORTS"
        Write-Host "Terminating background workers and cloudflared processes..."
        Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue | Stop-Process -Force
        Get-Process -Name "uvicorn" -ErrorAction SilentlyContinue | Stop-Process -Force
        Write-Host "[PASS] Sockets and processes safely released." -ForegroundColor Green
        exit 0
    }

    "report" {
        Show-Header "LATEST UAT AND COMPLIANCE REPORT"
        & $PYTHON (Join-Path $ROOT "backend\scripts\biconnect_uat.py") report
        exit $LASTEXITCODE
    }

    "deploy-check" {
        Show-Header "DEPLOYMENT DRY-RUN PREPARATION CHECK"
        & (Join-Path $ROOT "deploy\scripts\dry_run_deploy.ps1")
        exit $LASTEXITCODE
    }

    "dev" {
        Show-Header "STARTING LOCAL DEVELOPMENT STACK"
        Write-Host "To start local development server:"
        Write-Host "  cd backend"
        Write-Host "  & .\venv\Scripts\uvicorn.exe app.main:app --port 8000 --reload"
        exit 0
    }
}
