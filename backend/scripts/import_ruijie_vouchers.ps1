<#
.SYNOPSIS
    BiConnect - Ruijie Cloud Voucher Inventory Importer
.DESCRIPTION
    Safely imports pre-provisioned Ruijie vouchers from local CSV or JSON exports
    into the BiConnect voucher inventory database with AES-256-GCM encryption.
.PARAMETER FilePath
    Path to the Ruijie CSV or JSON export file.
.PARAMETER OperatorId
    Identifier of the operator performing this import (for audit ledger).
.PARAMETER Environment
    Target environment: 'production' (default) or 'sandbox'.
.EXAMPLE
    .\backend\scripts\import_ruijie_vouchers.ps1 -FilePath "C:\Data\ruijie_vouchers_20261108.csv" -OperatorId "OP-WAHYU"
#>
param(
    [Parameter(Mandatory=$true, HelpMessage="Path to Ruijie CSV/JSON voucher file")]
    [string]$FilePath,

    [Parameter(Mandatory=$false)]
    [string]$OperatorId = "OP-ADMIN",

    [Parameter(Mandatory=$false)]
    [ValidateSet("production", "sandbox")]
    [string]$Environment = "production",

    [Parameter(Mandatory=$false)]
    [switch]$PreflightOnly
)

$ErrorActionPreference = "Stop"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   BICONNECT - RUIJIE REAL VOUCHER INVENTORY IMPORTER       " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if (-not (Test-Path $FilePath)) {
    Write-Error "File not found: $FilePath"
    exit 1
}

$ResolvedPath = (Resolve-Path $FilePath).Path
Write-Host "Target Environment : $Environment" -ForegroundColor Yellow
Write-Host "Source File        : $ResolvedPath" -ForegroundColor Yellow
Write-Host "Operator ID        : $OperatorId" -ForegroundColor Yellow
Write-Host "Mode               : $(if ($PreflightOnly) { 'DRY-RUN PREFLIGHT ONLY' } else { 'IMPORT & ENCRYPT' })" -ForegroundColor Cyan
Write-Host "Encryption Engine  : AES-256-GCM (NIST SP 800-38D)" -ForegroundColor Green
Write-Host "------------------------------------------------------------"

$PythonExe = Join-Path $PSScriptRoot "..\..\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

$CliScript = Join-Path $PSScriptRoot "inventory_cli.py"

if ($PreflightOnly) {
    & $PythonExe $CliScript --environment $Environment preflight --file $ResolvedPath
    if ($LASTEXITCODE -eq 0) {
        Write-Host "`n[SUCCESS] Preflight validation completed successfully." -ForegroundColor Green
    } else {
        Write-Host "`n[WARNING] Preflight validation completed with warnings or errors." -ForegroundColor Yellow
        exit $LASTEXITCODE
    }
} else {
    & $PythonExe $CliScript --environment $Environment import --file $ResolvedPath --operator-id $OperatorId
    if ($LASTEXITCODE -eq 0) {
        Write-Host "`n[SUCCESS] Voucher inventory import completed and verified." -ForegroundColor Green
    } else {
        Write-Host "`n[FAILURE] Voucher inventory import failed with exit code $LASTEXITCODE." -ForegroundColor Red
        exit $LASTEXITCODE
    }
}
