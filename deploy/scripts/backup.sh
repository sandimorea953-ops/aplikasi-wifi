#!/usr/bin/env bash
# ==============================================================================
# BiConnect Production Database Backup Script (POSIX / Linux)
# Dumps PostgreSQL database binary-safe via docker cp, computes SHA256, rotates
# ==============================================================================
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-$(dirname "$0")/../backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
CONTAINER_NAME="${CONTAINER_NAME:-biconnect-postgres}"
DB_USER="${DB_USER:-biconnect_prod}"
DB_NAME="${DB_NAME:-biconnect_prod}"

mkdir -p "$BACKUP_DIR"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/biconnect_dump_${DB_NAME}_${TIMESTAMP}.sql.gz"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"

echo "=== BiConnect Database Backup Initiated: $(date) ==="
if ! docker ps --filter "name=${CONTAINER_NAME}" --filter "status=running" --format "{{.Names}}" | grep -q "${CONTAINER_NAME}"; then
    echo "ERROR: Container '${CONTAINER_NAME}' is not running." >&2
    exit 1
fi

TMP_DUMP="/tmp/biconnect_backup_${TIMESTAMP}.dump"
echo "Dumping database '${DB_NAME}' inside container..."
docker exec "${CONTAINER_NAME}" pg_dump -U "${DB_USER}" -d "${DB_NAME}" -F c -Z 6 -f "${TMP_DUMP}"
docker cp "${CONTAINER_NAME}:${TMP_DUMP}" "${BACKUP_FILE}"
docker exec "${CONTAINER_NAME}" rm -f "${TMP_DUMP}"

if [ ! -s "${BACKUP_FILE}" ]; then
    echo "ERROR: Backup file was not created or is zero bytes." >&2
    exit 2
fi

sha256sum "${BACKUP_FILE}" > "${CHECKSUM_FILE}"
echo "Backup created: ${BACKUP_FILE}"
echo "Checksum: $(cat "${CHECKSUM_FILE}")"

echo "Pruning backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "biconnect_dump_*" -type f -mtime +"${RETENTION_DAYS}" -delete

echo "=== Backup Completed Successfully ==="
