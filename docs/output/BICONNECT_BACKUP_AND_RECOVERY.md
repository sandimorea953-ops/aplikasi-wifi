# BICONNECT — SQLITE WAL BACKUP, RESTORE & INCIDENT RECOVERY

**Target Database (Production VPS):** `/var/lib/biconnect/customer_vault.sqlite` (SQLite WAL mode, `busy_timeout=10000ms`, `synchronous=NORMAL`)  
**Backup Location:** `/var/backups/biconnect/` (`0700 root:root`)  
**Retention Policy:** `14 days` (`RETENTION_DAYS=14`)  
**Baseline Repo Vault Status:** `.private/customer_vault.sqlite` (`106,496` bytes, SHA-256 `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`, `PRAGMA integrity_check == ok`, 9 tables) untouched during engineering & testing.

---

## 1. Automated Online WAL-Safe Backup (`deploy/scripts/backup_sqlite.sh`)

Never copy active `.sqlite`, `.sqlite-wal`, and `.sqlite-shm` files using raw `cp` while processes are writing. Instead, `backup_sqlite.sh` uses SQLite's online transactional backup API (`sqlite3.Connection.backup()`):
1. Opens `SOURCE_DB` in read-only URI mode (`mode=ro`, `timeout=15.0`) and streams consistent transactional pages to `/tmp/biconnect_vault_snapshot_<STAMP>.sqlite`.
2. Executes `PRAGMA integrity_check;` on the snapshot before compression (`ok` required; aborts non-zero otherwise).
3. Compresses snapshot to `/var/backups/biconnect/customer_vault_<UTC_STAMP>.sqlite.gz` with permissions `0600`.
4. Computes manifest `${ARCHIVE_FILE}.sha256` (`chmod 0600`).
5. Prunes archives older than `RETENTION_DAYS` (`14`).

**Verified Locally:** Exercised in `deploy/scripts/dry_run_ubuntu_vps.py` (`Backup & isolated restore integrity check -> PASS`, `integrity=ok`). Note that live VPS cron backups must also be verified off-host (e.g., encrypted copy synced to operator storage).

---

## 2. Non-Destructive Restore Verification (`deploy/scripts/verify_restore_sqlite.sh`)

Run automatically after every backup or on-demand to prove backups are restorable without touching production state:
1. Validates `sha256sum -c` against the `.sha256` sidecar.
2. Decompresses archive into isolated `/tmp/biconnect_restore_verify_*` directory (`trap rm -rf` cleanup).
3. Opens restored file read-only, verifies `PRAGMA integrity_check == ok`, asserts required tables (`customer_orders`, `customer_vouchers`) exist, and reports order & voucher counts.

---

## 3. Emergency Disaster Restore SOP (VPS)

Execute only when recovering from corruption or rollback of a bad state migration:
```bash
# 1. Halt writers cleanly
sudo systemctl stop biconnect-worker biconnect-backend

# 2. Pick and verify candidate backup archive first
sudo bash /opt/biconnect/current/deploy/scripts/verify_restore_sqlite.sh /var/backups/biconnect/customer_vault_<STAMP>.sqlite.gz

# 3. Quarantine damaged vault & sidecar WAL/SHM files (never overwrite in-place without quarantine)
STAMP=$(date +%s)
sudo mv /var/lib/biconnect/customer_vault.sqlite "/var/lib/biconnect/customer_vault_quarantine_${STAMP}.sqlite"
sudo rm -f /var/lib/biconnect/customer_vault.sqlite-wal /var/lib/biconnect/customer_vault.sqlite-shm

# 4. Decompress verified backup & restore ownership
sudo sh -c "gzip -dc /var/backups/biconnect/customer_vault_<STAMP>.sqlite.gz > /var/lib/biconnect/customer_vault.sqlite"
sudo chown biconnect:biconnect /var/lib/biconnect/customer_vault.sqlite
sudo chmod 0640 /var/lib/biconnect/customer_vault.sqlite

# 5. Restart services & run healthcheck
sudo systemctl start biconnect-backend biconnect-worker
sudo bash /opt/biconnect/current/deploy/scripts/healthcheck.sh
```

---

## 4. Application Code Rollback (`deploy/scripts/rollback.sh`) & Stop-Sale Incident SOP

- **Emergency Stop-Sale (P0 Financial Protection):**
  Set `BICONNECT_STOP_SALE_ENABLED=true` in `/etc/biconnect/biconnect.env` and run `sudo systemctl restart biconnect-backend`. Immediately halts new `POST /orders` (`503`) and WhatsApp checkout initiation while keeping voucher lookup/help online and draining paid `notification_outbox` rows.
- **Release Rollback:** Run `sudo bash /opt/biconnect/current/deploy/scripts/rollback.sh` to atomically switch `/opt/biconnect/current` -> `/opt/biconnect/previous`, restore prior unit definitions, restart `biconnect-backend` & `biconnect-worker`, and verify `/health` & `/ready`.
- **AES-256-GCM Keyring Continuity:** `VoucherKeyring` (`backend/app/core/voucher_crypto.py`) decodes key versions embedded in ciphertext envelopes; do not delete old decryption keys from keyring environment configuration until existing active vouchers expire or are re-encrypted.
