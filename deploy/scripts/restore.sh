#!/usr/bin/env bash
# ==============================================================================
# BiConnect Production Database Restore Script (POSIX / Linux)
# Verifies SHA256, recreates database, restores via binary-safe docker cp
# ==============================================================================
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <path-to-backup.sql.gz> [container_name] [db_user] [db_name]"
    exit 1
fi

BACKUP_FILE="$1"
CONTAINER_NAME="${2:-biconnect-postgres}"
DB_USER="${3:-biconnect_prod}"
DB_NAME="${4:-biconnect_prod}"

if [ ! -f "${BACKUP_FILE}" ]; then
    echo "ERROR: Backup file not found: ${BACKUP_FILE}" >&2
    exit 1
fi

CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [ -f "${CHECKSUM_FILE}" ]; then
    echo "Verifying SHA256 checksum..."
    sha256sum -c "${CHECKSUM_FILE}"
fi

read -rp "WARNING: This will overwrite '${DB_NAME}'. Type RESTORE-CONFIRM: " CONFIRM
if [ "${CONFIRM}" != "RESTORE-CONFIRM" ]; then
    echo "Restore aborted by user."
    exit 0
fi

echo "Terminating existing connections to '${DB_NAME}'..."
docker exec -i "${CONTAINER_NAME}" psql -U "${DB_USER}" -d postgres -c \
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();"

echo "Recreating database '${DB_NAME}'..."
docker exec -i "${CONTAINER_NAME}" psql -U "${DB_USER}" -d postgres -c "DROP DATABASE IF EXISTS ${DB_NAME};"
docker exec -i "${CONTAINER_NAME}" psql -U "${DB_USER}" -d postgres -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER};"

echo "Restoring database via binary-safe docker cp..."
TMP_RESTORE="/tmp/biconnect_restore_$(date +%s).dump"
docker cp "${BACKUP_FILE}" "${CONTAINER_NAME}:${TMP_RESTORE}"
docker exec -i "${CONTAINER_NAME}" pg_restore -U "${DB_USER}" -d "${DB_NAME}" --clean --if-exists --no-owner --no-privileges "${TMP_RESTORE}"
docker exec -i "${CONTAINER_NAME}" rm -f "${TMP_RESTORE}"

echo "Validating restore..."
docker exec -i "${CONTAINER_NAME}" psql -U "${DB_USER}" -d "${DB_NAME}" -c "\dt"

echo "=== Restore Completed Successfully ==="
