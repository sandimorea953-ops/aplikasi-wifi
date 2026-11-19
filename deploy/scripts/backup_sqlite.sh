#!/usr/bin/env bash
# ==============================================================================
# BiConnect Online WAL-Safe SQLite Vault Backup Script (Ubuntu 24.04)
# Uses Python sqlite3 online backup API -> gzip -> SHA-256 -> chmod 0600 -> prune
# ==============================================================================
set -euo pipefail

SOURCE_DB="${SOURCE_DB:-/var/lib/biconnect/customer_vault.sqlite}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/biconnect}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
PYTHON_BIN="${PYTHON_BIN:-/opt/biconnect/venv/bin/python}"

if [ ! -f "${SOURCE_DB}" ]; then
    echo "ERROR: Source SQLite vault not found at ${SOURCE_DB}" >&2
    exit 1
fi
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="python3"
fi

mkdir -p "${BACKUP_DIR}"
chmod 0700 "${BACKUP_DIR}"

STAMP=$(date -u +"%Y%m%d_%H%M%S")

cleanup() {
    rm -f /tmp/biconnect_*_snapshot_${STAMP}.sqlite
}
trap cleanup EXIT

backup_single_db() {
    local src_db="$1"
    local db_label="$2"
    if [ ! -f "${src_db}" ]; then
        echo "INFO: Skipping ${db_label} (not found at ${src_db})"
        return 0
    fi
    local tmp_snap="/tmp/biconnect_${db_label}_snapshot_${STAMP}.sqlite"
    local arc_file="${BACKUP_DIR}/${db_label}_${STAMP}.sqlite.gz"
    local sha_file="${arc_file}.sha256"

    echo "Creating transactional online SQLite snapshot for ${db_label}..."
    "${PYTHON_BIN}" - "${src_db}" "${tmp_snap}" <<'PY'
import sqlite3, sys
src_path, dst_path = sys.argv[1], sys.argv[2]
src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True, timeout=15.0)
dst = sqlite3.connect(dst_path)
with dst:
    src.backup(dst)
check = dst.execute("PRAGMA integrity_check;").fetchone()[0]
src.close()
dst.close()
if check != "ok":
    raise SystemExit(f"Backup integrity_check failed: {check}")
PY

    gzip -c "${tmp_snap}" > "${arc_file}"
    chmod 0600 "${arc_file}"
    rm -f "${tmp_snap}"

    sha256sum "${arc_file}" > "${sha_file}"
    chmod 0600 "${sha_file}"

    echo "BACKUP COMPLETE: ${arc_file}"
    cat "${sha_file}"
}

echo "[1/3] Backing up primary customer vault..."
backup_single_db "${SOURCE_DB}" "customer_vault"

echo "[2/3] Backing up durable WhatsApp pilot state if present..."
PILOT_DB="${PILOT_DB:-/var/lib/biconnect/api-co-id-pilot.sqlite}"
backup_single_db "${PILOT_DB}" "api_co_id_pilot"

echo "[3/3] Pruning backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "*.sqlite.gz*" -type f -mtime +"${RETENTION_DAYS}" -delete
