#!/usr/bin/env bash
# ==============================================================================
# BiConnect SQLite Backup Restore-Verification Script (Non-Destructive)
# Verifies SHA-256 checksum, extracts to isolated tmp directory, validates PRAGMA
# integrity_check and table counts WITHOUT touching live customer_vault.sqlite.
# ==============================================================================
set -euo pipefail

BACKUP_FILE="${1:-}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/biconnect}"

if [ -z "${BACKUP_FILE}" ]; then
    BACKUP_FILE=$(ls -1t "${BACKUP_DIR}"/customer_vault_*.sqlite.gz 2>/dev/null | head -n 1 || true)
fi

if [ -z "${BACKUP_FILE}" ] || [ ! -f "${BACKUP_FILE}" ]; then
    echo "ERROR: No backup archive found to verify." >&2
    exit 1
fi

SHA_FILE="${BACKUP_FILE}.sha256"
if [ ! -f "${SHA_FILE}" ]; then
    echo "ERROR: Missing checksum file ${SHA_FILE}." >&2
    exit 2
fi

WORKDIR=$(mktemp -d /tmp/biconnect_restore_verify_XXXXXX)
cleanup() {
    rm -rf "${WORKDIR}"
}
trap cleanup EXIT

echo "[1/3] Verifying SHA-256 checksum for $(basename "${BACKUP_FILE}")..."
(cd "$(dirname "${BACKUP_FILE}")" && sha256sum -c "$(basename "${SHA_FILE}")")

echo "[2/3] Decompressing backup into isolated temp sandbox..."
RESTORED_DB="${WORKDIR}/restored_vault.sqlite"
gzip -dc "${BACKUP_FILE}" > "${RESTORED_DB}"

echo "[3/3] Running PRAGMA integrity_check and core table checks..."
python3 - "${RESTORED_DB}" <<'PY'
import sqlite3, sys
db_path = sys.argv[1]
conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
integ = conn.execute("PRAGMA integrity_check;").fetchone()[0]
if integ != "ok":
    raise SystemExit(f"RESTORE INTEGRITY CHECK FAILED: {integ}")
tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
required = {"customer_orders", "customer_vouchers"}
missing = required - tables
if missing:
    raise SystemExit(f"MISSING CORE TABLES IN RESTORED BACKUP: {missing}")
orders = conn.execute("SELECT COUNT(*) FROM customer_orders").fetchone()[0]
vouchers = conn.execute("SELECT COUNT(*) FROM customer_vouchers").fetchone()[0]
print(f"VERIFIED RESTORE: integrity={integ}, tables={len(tables)}, orders={orders}, vouchers={vouchers}")
conn.close()
PY

echo "RESTORE VERIFICATION PASSED (Live vault was not modified)."
