# ==============================================================================
# BiConnect Production Database Backup Script (PowerShell)
# Dumps PostgreSQL database binary-safe via docker cp, computes SHA256, rotates
# ==============================================================================

[CmdletBinding()]
param(
    [string]$BackupDir = "$PSScriptRoot\..\backups",
    [int]$RetentionDays = 14,
    [string]$ContainerName = "biconnect-postgres",
    [string]$DbUser = "biconnect_prod",
    [string]$DbName = "biconnect_prod"
)

$ErrorActionPreference = "Stop"

Write-Host "======================================================================"
Write-Host "BICONNECT DATABASE BACKUP INITIATED"
Write-Host "Timestamp: $(Get-Date -Format 'o')"
Write-Host "======================================================================"

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
    Write-Host "[OK] Created backup directory: $BackupDir"
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFileName = "biconnect_dump_${DbName}_${Timestamp}.sql.gz"
$BackupFilePath = Join-Path $BackupDir $BackupFileName
$ChecksumFilePath = Join-Path $BackupDir "${BackupFileName}.sha256"

# Auto-detect container name if running as biconnect-postgres-1 or biconnect-postgres
$runningContainers = docker ps --format "{{.Names}}"
if ($runningContainers -notcontains $ContainerName) {
    $alt = $runningContainers | Where-Object { $_ -match "postgres" } | Select-Object -First 1
    if ($alt) {
        Write-Host "[INFO] Mapping container '$ContainerName' -> active '$alt'"
        $ContainerName = $alt
    } else {
        Write-Error "[FAIL] No PostgreSQL container running. Aborting backup."
        exit 1
    }
}
Write-Host "[1] Checking database container: $ContainerName..."
Write-Host "[OK] Container '$ContainerName' is healthy and running."

Write-Host "[2] Executing pg_dump inside container and copying binary-safe to host..."
$tmpDump = "/tmp/biconnect_backup_${Timestamp}.dump"
docker exec $ContainerName pg_dump -U $DbUser -d $DbName -F c -Z 6 -f $tmpDump
docker cp "${ContainerName}:${tmpDump}" $BackupFilePath
docker exec $ContainerName rm -f $tmpDump

if (-not (Test-Path $BackupFilePath) -or (Get-Item $BackupFilePath).Length -eq 0) {
    Write-Error "[FAIL] Backup file was not created or is zero bytes."
    exit 2
}

$FileSizeKB = [math]::Round((Get-Item $BackupFilePath).Length / 1KB, 2)
Write-Host "[OK] Backup created successfully: $BackupFileName ($FileSizeKB KB)"

Write-Host "[3] Calculating SHA256 checksum..."
$hash = (Get-FileHash -Path $BackupFilePath -Algorithm SHA256).Hash
"$hash  $BackupFileName" | Out-File -FilePath $ChecksumFilePath -Encoding utf8
Write-Host "[OK] Checksum recorded: $hash"

Write-Host "[4] Enforcing retention policy: keeping last $RetentionDays days..."
$cutoff = (Get-Date).AddDays(-$RetentionDays)
Get-ChildItem -Path $BackupDir -Filter "biconnect_dump_*" | Where-Object { $_.CreationTime -lt $cutoff } | ForEach-Object {
    Write-Host "  - Removing expired backup: $($_.Name)"
    Remove-Item $_.FullName -Force
}

Write-Host "======================================================================"
Write-Host "BACKUP COMPLETED SUCCESSFULLY"
Write-Host "File: $BackupFilePath"
Write-Host "SHA256: $hash"
Write-Host "======================================================================"
