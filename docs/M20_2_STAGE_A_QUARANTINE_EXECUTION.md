# BICONNECT M20.2 — STAGE A: PRODUCTION VOUCHER QUARANTINE EXECUTION REPORT

**Document ID:** `DOC-M20-2-STAGE-A-EXECUTION-01`  
**Milestone:** M20.2 Stage A  
**Status:** `M20_2_STAGE_A_QUARANTINE_VERIFIED`  
**Target Verdict:** `M20_2_STAGE_A_QUARANTINE_VERIFIED — STAGE_B_WRITE_APPROVAL_PENDING`  
**Date:** 2026-11-22  
**Target Server:** Production VPS `139.190.99.196` (Ubuntu 24.04 LTS, kernel `6.8.0-111-generic x86_64`)  
**Target Database:** `/var/lib/biconnect/customer_vault.sqlite`  
**Target Record:** `INV-388279CFE5E1`  
**Package:** `BOT_7HARI_30GB`  
**Operator Authorization:** `OP-ADMIN-M20.2-AUTHORIZED`  

---

## 1. Executive Summary

In Milestone M20.2 Stage A, following explicit operator authorization, an atomic single-record quarantine transaction was executed on the production SQLite database `/var/lib/biconnect/customer_vault.sqlite` on VPS `139.190.99.196`.

The target record **`INV-388279CFE5E1`**, corresponding to the authentic Ruijie Cloud voucher UUID `f152e95ddaa841899c59dbb09a5125e3` (masked code `r8***ae`, SHA-256 hash `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`), was transitioned from `AVAILABLE` to `QUARANTINED` with reason `CLOUD_ALREADY_IN_USE`.

### Key Outcomes:
1. **Zero Cloud Disruption:** Ruijie Cloud voucher `f152e95ddaa841899c59dbb09a5125e3` remains completely untouched and continues serving active network traffic on gateway `EG310GH-P-E` (status `2` `IN_USE`, 1 active client, 2981.0 MB traffic consumed).
2. **Zero Customer Impact:** Exactly 0 customer orders and 0 customer vouchers are associated with `INV-388279CFE5E1`.
3. **Allocation Path Safety:** Database allocation logic strictly requires `status = 'AVAILABLE'`, ensuring that `INV-388279CFE5E1` can never be reserved or sold to customers.
4. **Pre-Mutation Safety Drill:** Full WAL truncation checkpoint and backup completed (`51b6f814a75cffb992c1f9ccdadc7ae90fa76ab0125e44141b02d64920d9292b`), followed by a successful isolated restore drill before any production mutation.
5. **Exact Atomic Mutation:** Exactly 1 row in `real_voucher_inventory` updated; exactly 1 audit row appended to `inventory_audit_ledger` (`LED-Q-40D36C99352A`).
6. **Post-Mutation Integrity:** Database integrity check returned `ok`. Exactly 40 total inventory records remain (39 `AVAILABLE`, 1 `QUARANTINED`, 0 `RESERVED`, 0 `ISSUED`). Exactly 41 ledger rows exist.
7. **Stage B Safety Boundary:** Zero cloud write requests (`POST /voucher/create`) were dispatched. Stage B remains strictly gated awaiting separate operator approval.

---

## 2. Pre-Mutation Identity & Telemetry Verification

### 2.1 Cryptographic Identity Reconciliation
A forensic audit confirmed that the voucher SHA-256 hash `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4` corresponds to:
- **Production Database Inventory ID:** `INV-388279CFE5E1`
- *(Note: `INV-2883BB16AFAB` was a transient ID generated during offline isolated staging and was never present in production).*
- **Package Code:** `BOT_7HARI_30GB`
- **Masked Code:** `r8***ae`
- **Source Batch:** `BATCH-CB98E9AE` (`PILOT-M16.7-20261120-BOT_7HARI_30GB-B01`)

### 2.2 Live Ruijie Cloud Open API Telemetry
Queried live via `GET /service/api/open/auth/voucher/getList/8141116`:
- **UUID:** `f152e95ddaa841899c59dbb09a5125e3`
- **Tenant ID:** `UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`
- **Package Name:** `BOT_7HARI_30GB`
- **User Group ID:** `741679`
- **Status:** `2` (`IN_USE`)
- **Current Active Clients:** `1`
- **Cumulative Traffic Consumed:** `2981.0 MB`
- **Time In Use:** `1721 minutes`
- **Gateway Hardware:** `EG310GH-P-E`

### 2.3 Customer Vault Baseline
- Total records in `real_voucher_inventory`: `40`
- Status distribution: `AVAILABLE: 40`, `RESERVED: 0`, `ISSUED: 0`, `QUARANTINED: 0`
- `customer_orders` count: `0`
- `customer_vouchers` count: `0`
- `inventory_audit_ledger` count: `40`

---

## 3. Pre-Mutation Backup & Isolated Restore Drill

### 3.1 WAL Checkpoint & Backup Creation
```bash
sudo -u biconnect sqlite3 /var/lib/biconnect/customer_vault.sqlite "PRAGMA wal_checkpoint(TRUNCATE);"
# Output: 0|0|0 (Truncate successful)

sudo -n cp /var/lib/biconnect/customer_vault.sqlite /var/backups/biconnect/customer_vault_pre_m20_2_stage_a_20261122_122645.sqlite
sudo -n chmod 600 /var/backups/biconnect/customer_vault_pre_m20_2_stage_a_20261122_122645.sqlite
```

### 3.2 Backup SHA-256 Checksum
- **Backup File:** `/var/backups/biconnect/customer_vault_pre_m20_2_stage_a_20261122_122645.sqlite`
- **SHA-256 Checksum:** `51b6f814a75cffb992c1f9ccdadc7ae90fa76ab0125e44141b02d64920d9292b`

### 3.3 Isolated Restore Drill
- Restored backup to temporary sandbox `/tmp/restore_drill_m20_2_20261122_122645.sqlite`.
- Executed `PRAGMA integrity_check;` -> Result: `ok`.
- Executed status count query -> Result: `AVAILABLE|40`.
- Verified target record presence -> Result: `INV-388279CFE5E1|BOT_7HARI_30GB|AVAILABLE|3c1e8e49c587...`.
- Cleaned up drill temporary database. Restore drill passed 100%.

---

## 4. Atomic Quarantine Transaction Execution

### 4.1 Transaction Code
The transaction was executed directly on VPS `139.190.99.196` under user `biconnect` via `/usr/bin/python3`:

```python
import sqlite3
import sys

DB_PATH = "/var/lib/biconnect/customer_vault.sqlite"
TARGET_INV_ID = "INV-388279CFE5E1"
TARGET_PACKAGE = "BOT_7HARI_30GB"
TARGET_HASH = "3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4"
TARGET_STATUS = "QUARANTINED"
OPERATOR_ID = "OP-ADMIN-M20.2-AUTHORIZED"
REASON = "CLOUD_ALREADY_IN_USE"
NOTES = "M20.2 Stage A: Cloud voucher in-use on hardware"

conn = sqlite3.connect(DB_PATH, timeout=30.0)
conn.isolation_level = None

try:
    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE;")
    
    # 1. Condition verification inside write lock
    cursor.execute(
        "SELECT inventory_id, package_code, status, code_hash, assigned_order_id FROM real_voucher_inventory WHERE inventory_id = ?",
        (TARGET_INV_ID,)
    )
    row = cursor.fetchone()
    if not row:
        raise RuntimeError(f"Target record {TARGET_INV_ID} not found")
    inv_id, pkg, status, code_hash, assigned_order = row
    if pkg != TARGET_PACKAGE or status != "AVAILABLE" or code_hash != TARGET_HASH or assigned_order is not None:
        raise RuntimeError("Precondition failure inside transaction")
        
    # 2. Atomic single-row update
    cursor.execute(
        """
        UPDATE real_voucher_inventory
        SET status = ?, notes = COALESCE(notes || '; ', '') || ?
        WHERE inventory_id = ? AND status = 'AVAILABLE' AND code_hash = ? AND assigned_order_id IS NULL;
        """,
        (TARGET_STATUS, NOTES, TARGET_INV_ID, TARGET_HASH)
    )
    if cursor.rowcount != 1:
        raise RuntimeError(f"Expected exactly 1 updated row, got {cursor.rowcount}")
        
    # 3. Append immutable audit ledger record
    cursor.execute("SELECT hex(randomblob(6));")
    rand_hex = cursor.fetchone()[0]
    ledger_id = f"LED-Q-{rand_hex}"
    
    cursor.execute(
        """
        INSERT INTO inventory_audit_ledger (
            ledger_id, inventory_id, package_code, action,
            before_status, after_status, order_id, operator_id,
            reason, created_at
        ) VALUES (?, ?, ?, 'QUARANTINE', 'AVAILABLE', ?, NULL, ?, ?, datetime('now'));
        """,
        (ledger_id, TARGET_INV_ID, TARGET_PACKAGE, TARGET_STATUS, OPERATOR_ID, REASON)
    )
    if cursor.rowcount != 1:
        raise RuntimeError(f"Expected exactly 1 audit row inserted, got {cursor.rowcount}")
        
    cursor.execute("COMMIT;")
    print("TRANSACTION_COMMITTED_SUCCESSFULLY")
    print(f"LEDGER_ID={ledger_id}")
    print(f"INVENTORY_ID={TARGET_INV_ID}")
    print(f"STATUS={TARGET_STATUS}")
except Exception as e:
    cursor.execute("ROLLBACK;")
    print(f"TRANSACTION_ROLLED_BACK: {e}", file=sys.stderr)
    sys.exit(1)
finally:
    conn.close()
```

### 4.2 Execution Telemetry
- **Timestamp:** `2026-11-22 12:27:52 UTC`
- **Result:** `TRANSACTION_COMMITTED_SUCCESSFULLY`
- **Ledger ID:** `LED-Q-40D36C99352A`
- **Updated Inventory ID:** `INV-388279CFE5E1`
- **Rows Modified:** Exactly `1`
- **Audit Rows Inserted:** Exactly `1`

---

## 5. Post-Quarantine Verification & Invariant Proof

### 5.1 Production SQLite Invariants
1. **Integrity Check:** `PRAGMA integrity_check;` returned `ok`.
2. **Total Records:** `40` (invariant preserved).
3. **Status Breakdown:**
   - `AVAILABLE`: `39`
   - `QUARANTINED`: `1` (`INV-388279CFE5E1`)
   - `RESERVED`: `0`
   - `ISSUED`: `0`
4. **Package Breakdown:**
   - 9 packages with `4 AVAILABLE` each: `BOT_14HARI_50GB`, `BOT_1HARI_5GB`, `BOT_2AKUN_150GB`, `BOT_30HARI_100GB`, `BOT_30HARI_150GB_1HP`, `BOT_30HARI_80GB`, `BOT_3AKUN_200GB`, `BOT_3HARI_15GB`, `BOT_8JAM_2GB` (36 total).
   - `BOT_7HARI_30GB`: `3 AVAILABLE`, `1 QUARANTINED` (4 total).
   - Total inventory rows: `40`.
5. **Audit Ledger Count:** `41` (40 import records + 1 quarantine record).

### 5.2 Allocation Path Exclusion Verification
Simulating `CustomerDataStore.reserve_inventory_voucher()`:
```sql
SELECT inventory_id FROM real_voucher_inventory
WHERE package_code = 'BOT_7HARI_30GB' AND status = 'AVAILABLE'
ORDER BY created_at ASC;
```
- **Returned Eligible IDs:** `['INV-CE6C73FE2CD0', 'INV-863556000CA8', 'INV-C8A4BD34DF32']` (count: 3).
- **Target `INV-388279CFE5E1` Included:** `False` (100% excluded from customer allocation).

### 5.3 Live Production Service Status
- Local Backend `/health`: `200 OK` `{"status":"ok"}`
- Local Backend `/ready`: `200 OK` `{"status":"ready","checks":{"vault_sqlite":"ok","production_config":"ok","ai_controller_mode":"DRY_RUN"}}`
- Public API `https://api.biconnect.click/health`: `200 OK`
- Admin Dashboard `https://admin.biconnect.click`: `302 Found` (Cloudflare Access protected)

---

## 6. Safety Boundary Enforcement

- [x] **Zero Cloud Disconnections:** Active Wi-Fi client on hardware gateway `EG310GH-P-E` was NOT kicked or unauthenticated.
- [x] **Zero Cloud Deletions:** Voucher `f152e95ddaa841899c59dbb09a5125e3` was NOT deleted from Ruijie Cloud.
- [x] **Zero Cloud Writes Dispatched:** No `POST /voucher/create` or any mutation API calls were dispatched.
- [x] **Commercial Interlocks Maintained:** `STOP_SALE=true`, WhatsApp `MOCK`, DOKU payment deferred.
- [x] **Stage B Gate Enforced:** Stage B controlled single-voucher write pilot remains strictly gated until explicit operator approval is received.
