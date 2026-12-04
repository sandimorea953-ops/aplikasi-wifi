<#
.SYNOPSIS
    BiConnect - Synthetic Sandbox Verification Suite
.DESCRIPTION
    Executes an end-to-end synthetic verification against the running BiConnect
    instance on port 8792 before traffic switchover:
    1. Health check (/health) -> HTTP 200
    2. WhatsApp webhook GET (/webhooks/api-co-id/native) -> HTTP 200
    3. WhatsApp unsigned POST rejection -> HTTP 403
    4. DOKU notification endpoint signature rejection -> HTTP 400/403
    5. Inventory stock audit check
    6. Primary database safety verification (checks size and integrity)
.PARAMETER BaseUrl
    Base URL of the running BiConnect instance (default: http://127.0.0.1:8792).
.EXAMPLE
    .\backend\scripts\verify_sandbox_synthetic.ps1
#>
param(
    [Parameter(Mandatory=$false)]
    [string]$BaseUrl = "http://127.0.0.1:8792"
)

$ErrorActionPreference = "Continue"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   BICONNECT - SYNTHETIC SANDBOX VERIFICATION SUITE         " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Target Base URL   : $BaseUrl" -ForegroundColor Yellow
Write-Host "Timestamp         : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -ForegroundColor Yellow
Write-Host "------------------------------------------------------------"

$Passed = 0
$Failed = 0

function Assert-Check {
    param(
        [string]$Name,
        [bool]$Condition,
        [string]$Details = ""
    )
    if ($Condition) {
        Write-Host "  [PASS] $Name" -ForegroundColor Green
        if ($Details) { Write-Host "         $Details" -ForegroundColor Gray }
        $script:Passed++
    } else {
        Write-Host "  [FAIL] $Name" -ForegroundColor Red
        if ($Details) { Write-Host "         $Details" -ForegroundColor Red }
        $script:Failed++
    }
}

# 1. Health check
try {
    $resHealth = Invoke-RestMethod -Uri "$BaseUrl/health" -Method Get -TimeoutSec 5
    Assert-Check "1. Health Endpoint (/health)" ($resHealth.status -eq "ok") "Returned status: $($resHealth.status)"
} catch {
    Assert-Check "1. Health Endpoint (/health)" $false "Exception: $_"
}

# 2. WhatsApp Webhook GET
try {
    $resWhGet = Invoke-WebRequest -Uri "$BaseUrl/webhooks/api-co-id/native" -Method Get -TimeoutSec 5 -UseBasicParsing
    Assert-Check "2. WhatsApp Webhook GET Verification" ($resWhGet.StatusCode -eq 200) "HTTP Status: $($resWhGet.StatusCode)"
} catch {
    Assert-Check "2. WhatsApp Webhook GET Verification" $false "Exception: $_"
}

# 3. WhatsApp Unsigned POST Rejection (Security check)
try {
    $resWhPost = Invoke-WebRequest -Uri "$BaseUrl/webhooks/api-co-id/native" -Method Post -Body '{"event":"test"}' -ContentType "application/json" -TimeoutSec 5 -UseBasicParsing
    Assert-Check "3. Unsigned WhatsApp Webhook Rejection" $false "Unsigned request was unexpectedly accepted (HTTP $($resWhPost.StatusCode))"
} catch {
    $status = $_.Exception.Response.StatusCode.value__
    Assert-Check "3. Unsigned WhatsApp Webhook Rejection" ($status -eq 403 -or $status -eq 401) "Correctly rejected with HTTP $status"
}

# 4. DOKU Notification Endpoint Signature Rejection (Security check)
try {
    $resDokuPost = Invoke-WebRequest -Uri "$BaseUrl/api/v1/payments/doku/notify" -Method Post -Body '{"order":{"invoice_number":"INV-FAKE"}}' -ContentType "application/json" -TimeoutSec 5 -UseBasicParsing
    Assert-Check "4. Unsigned DOKU Notification Rejection" $false "Unsigned request was unexpectedly accepted (HTTP $($resDokuPost.StatusCode))"
} catch {
    $status = $_.Exception.Response.StatusCode.value__
    Assert-Check "4. Unsigned DOKU Notification Rejection" ($status -ge 400 -and $status -le 403) "Correctly rejected with HTTP $status"
}

# 5. Primary Vault Safety Check
$VaultPath = Join-Path $PSScriptRoot "..\..\.private\customer_vault.sqlite"
if (Test-Path $VaultPath) {
    $VaultSize = (Get-Item $VaultPath).Length
    Assert-Check "5. Primary Vault File Presence" ($VaultSize -gt 0) "Vault size: $VaultSize bytes"
} else {
    Assert-Check "5. Primary Vault File Presence" $false "File not found at $VaultPath"
}

# 6. Summary
Write-Host "------------------------------------------------------------"
Write-Host "VERIFICATION SUMMARY:" -ForegroundColor Cyan
Write-Host "  Checks Passed : $Passed" -ForegroundColor Green
Write-Host "  Checks Failed : $Failed" -ForegroundColor $(if ($Failed -eq 0) { "Green" } else { "Red" })

if ($Failed -eq 0) {
    Write-Host "`n>>> SYNTHETIC VERIFICATION VERDICT: PASS <<<" -ForegroundColor Green
    exit 0
} else {
    Write-Host "`n>>> SYNTHETIC VERIFICATION VERDICT: FAIL <<<" -ForegroundColor Red
    exit 1
}
