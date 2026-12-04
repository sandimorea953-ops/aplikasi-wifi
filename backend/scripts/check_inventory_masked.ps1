<#
.SYNOPSIS
    BiConnect - Real Voucher Inventory Stock Audit & Masked Viewer
.DESCRIPTION
    Audits the current pre-provisioned Ruijie voucher stock by package,
    displaying counts of AVAILABLE, RESERVED, and ASSIGNED vouchers.
    Optionally displays recent vouchers with masked codes (RJ-***-1234)
    ensuring zero leakage of at-rest secrets.
.PARAMETER Environment
    Target environment: 'production' (default) or 'sandbox'.
.PARAMETER Detail
    Switch to display list of individual items with masked codes.
.PARAMETER PackageCode
    Filter list by package code (e.g. '8JAM_2GB', '1HARI_5GB').
.PARAMETER Limit
    Maximum number of items to display in detail mode (default: 50).
.EXAMPLE
    .\backend\scripts\check_inventory_masked.ps1
    .\backend\scripts\check_inventory_masked.ps1 -Detail -PackageCode "8JAM_2GB"
#>
param(
    [Parameter(Mandatory=$false)]
    [ValidateSet("production", "sandbox")]
    [string]$Environment = "production",

    [Parameter(Mandatory=$false)]
    [switch]$Detail,

    [Parameter(Mandatory=$false)]
    [string]$PackageCode = "",

    [Parameter(Mandatory=$false)]
    [int]$Limit = 50
)

$ErrorActionPreference = "Stop"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   BICONNECT - VOUCHER INVENTORY AUDIT & STOCK VIEWER       " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

$PythonExe = Join-Path $PSScriptRoot "..\..\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

$CliScript = Join-Path $PSScriptRoot "inventory_cli.py"

# 1. Always display summary
& $PythonExe $CliScript --environment $Environment summary

# 2. Display detail if requested
if ($Detail) {
    $ArgsList = @("--environment", $Environment, "list", "--limit", $Limit)
    if ($PackageCode) {
        $ArgsList += @("--package-code", $PackageCode)
    }
    & $PythonExe $CliScript @ArgsList
}
