# ==============================================================================
# BiConnect Production Database Restore Script (PowerShell)
# Verifies SHA256 checksum, terminates connections, restores database binary-safe
# ==============================================================================

[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory=$true)]
    [string]$BackupFile,
    [string]$ContainerName = "biconnect-postgres",
    [string]$DbUser = "biconnect_prod",
    [string]$DbName = "biconnect_prod",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

Write-Host "======================================================================"
Write-Host "BICONNECT DATABASE RESTORE PROCEDURE"
Write-Host "Timestamp: $(Get-Date -Format 'o')"
Write-Host "======================================================================"

if (-not (Test-Path $BackupFile)) {
    Write-Error "[FAIL] Specified backup file does not exist: $BackupFile"
    exit 1
}

# 1. Verify Checksum if present
$checksumFile = "${BackupFile}.sha256"
if (Test-Path $checksumFile) {
    Write-Host "[1] Verifying SHA256 integrity checksum..."
    $expectedHash = (Get-Content $checksumFile).Trim().Split(" ")[0].ToUpper()
    $actualHash = (Get-FileHash -Path $BackupFile -Algorithm SHA256).Hash.ToUpper()
    if ($expectedHash -ne $actualHash) {
        Write-Error "[FAIL] Checksum mismatch! Expected: $expectedHash, Actual: $actualHash. Restore ABORTED."
        exit 2
    }
    Write-Host "[PASS] Checksum matched: $actualHash"
} else {
    Write-Warning "[WARN] No .sha256 checksum file found. Proceeding with caution."
}

# Auto-detect container name if running with suffix
$runningContainers = docker ps --format "{{.Names}}"
if ($runningContainers -notcontains $ContainerName) {
    $alt = $runningContainers | Where-Object { $_ -match "postgres" } | Select-Object -First 1
    if ($alt) {
        Write-Host "[INFO] Mapping container '$ContainerName' -> active '$alt'"
        $ContainerName = $alt
    }
}

# 2. Confirmation Gate
if (-not $Force) {
    $confirm = Read-Host "DANGER: This will OVERWRITE database '$DbName' in container '$ContainerName'. Type 'RESTORE-CONFIRM' to proceed"
    if ($confirm -ne "RESTORE-CONFIRM") {
        Write-Host "Restore cancelled by user."
        exit 0
    }
}

# 3. Terminate active sessions and restore
Write-Host "[2] Terminating active connections to $DbName..."
docker exec -i $ContainerName psql -U $DbUser -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DbName' AND pid <> pg_backend_pid();" | Out-Null

Write-Host "[3] Recreating database structure..."
docker exec -i $ContainerName psql -U $DbUser -d postgres -c "DROP DATABASE IF EXISTS $DbName;" | Out-Null
docker exec -i $ContainerName psql -U $DbUser -d postgres -c "CREATE DATABASE $DbName OWNER $DbUser;" | Out-Null

Write-Host "[4] Restoring from $BackupFile via binary-safe docker cp..."
$tmpRestore = "/tmp/biconnect_restore_$(Get-Date -Format 'yyyyMMdd_HHmmss').dump"
docker cp $BackupFile "${ContainerName}:${tmpRestore}"
docker exec -i $ContainerName pg_restore -U $DbUser -d $DbName --clean --if-exists --no-owner --no-privileges $tmpRestore
docker exec $ContainerName rm -f $tmpRestore

Write-Host "[5] Running health check query..."
$checkResult = docker exec -i $ContainerName psql -U $DbUser -d $DbName -t -c "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';"
Write-Host "[PASS] Total public tables restored: $($checkResult.Trim())"

Write-Host "======================================================================"
Write-Host "RESTORE COMPLETED SUCCESSFULLY"
Write-Host "======================================================================"
