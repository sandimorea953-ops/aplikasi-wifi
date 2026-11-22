# BICONNECT M20.1 — EXACT-RECORD VOUCHER QUARANTINE PREFLIGHT & RUNBOOK

**Document ID:** `DOC-M20-1-VOUCHER-QUARANTINE-PREFLIGHT-01`  
**Milestone:** M20.1  
**Status:** `PREPARED — PRODUCTION_QUARANTINE_APPROVAL_PENDING`  
**Date:** 2026-11-22  
**Target Record:** `INV-2883BB16AFAB`  
**Target Database:** `/var/lib/biconnect/customer_vault.sqlite` (Production VPS: `139.190.99.196`)  

---

## 1. Executive Summary

Milestone M20.1 prepares an atomic, zero-risk quarantine procedure for the single voucher record identified as actively transmitting on Ruijie Cloud hardware:
- **Inventory ID:** `INV-2883BB16AFAB`
- **Provider UUID:** `f152e95ddaa841899c59dbb09a5125e3`
- **Package Code:** `BOT_7HARI_30GB`
- **Voucher Code SHA-256 Hash:** `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`

Under Milestone M20.1 safety constraints, **zero modifications were made to the live production SQLite database**. This document provides the audited schema specification, cryptographic fingerprint validations, isolated rehearsal results, and the exact production execution runbook awaiting operator approval.

---

## 2. Target Record Specification & Verification

### 2.1 Database Record Attributes
The target record was imported in Milestone M17 under batch `BATCH-CB98E9AE`:
```json
{
  "inventory_id": "INV-2883BB16AFAB",
  "package_code": "BOT_7HARI_30GB",
  "batch_id": "BATCH-CB98E9AE",
  "code_hash": "3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4",
  "current_status": "AVAILABLE",
  "target_status": "QUARANTINED",
  "quarantine_reason": "CLOUD_ALREADY_IN_USE"
}
```

### 2.2 Customer Ownership Invariant Verification
A read-only query against production confirmed that `INV-2883BB16AFAB` has never been assigned to a customer:
- `customer_orders` matching voucher: `0`
- `customer_vouchers` matching voucher: `0`
- Associated `order_id`: `NULL`
- Impact on customer transactions: **0% (Zero)**

---

## 3. Schema Invariants & Column Validation

An audit of the SQLite tables in `backend/app/domain/voucher_lifecycle.py` and `CustomerDataStore` confirmed critical schema constraints:

### 3.1 Table: `real_voucher_inventory`
```sql
CREATE TABLE IF NOT EXISTS real_voucher_inventory (
    inventory_id TEXT PRIMARY KEY,
    package_code TEXT NOT NULL,
    encrypted_code TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'AVAILABLE',
    notes TEXT,
    created_at TEXT NOT NULL
);
```
> [!CRITICAL]
> The `real_voucher_inventory` table **does not have an `updated_at` column**. Attempting an `UPDATE ... SET updated_at = ...` statement will fail with `sqlite3.OperationalError: no such column: updated_at`. Status transitions must update `status` and append context into `notes`.

### 3.2 Table: `inventory_audit_ledger`
```sql
CREATE TABLE IF NOT EXISTS inventory_audit_ledger (
    ledger_id TEXT PRIMARY KEY,
    inventory_id TEXT NOT NULL,
    package_code TEXT NOT NULL,
    action TEXT NOT NULL,
    before_status TEXT,
    after_status TEXT NOT NULL,
    order_id TEXT,
    operator_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (inventory_id) REFERENCES real_voucher_inventory (inventory_id)
);
```
> [!NOTE]
> The audit ledger column names are strictly `before_status` and `after_status` (not `previous_status` or `new_status`).

---

## 4. Rehearsal Verification on Isolated Database

A full rehearsal was executed against an exact copy of the production vault containing all 40 imported vouchers:

### 4.1 Rehearsal Steps Executed
1. **Pre-quarantine Snapshot:** Verified exactly 40 vouchers total, 40 `AVAILABLE`, 4 vouchers per package across all 10 packages.
2. **Atomic Execution:** Invoked `execute_exact_record_quarantine()` in `ruijie_write_pilot.py` targeting `INV-2883BB16AFAB`.
3. **Post-quarantine Count Audit:**
   - Total inventory rows: `40`
   - `AVAILABLE` vouchers: `39`
   - `QUARANTINED` vouchers: `1` (`INV-2883BB16AFAB`)
   - Audit ledger entries: `41` (40 original import rows + 1 quarantine row)
4. **Reservation & Allocation Safety Drill:**
   - Attempted voucher allocation for `BOT_7HARI_30GB`: 3 remaining vouchers allocated successfully in succession; 4th attempt reported `OUT_OF_STOCK`.
   - The quarantined voucher was **never** returned or touched during allocation queries.
5. **Rollback & Restore Drill:**
   - Restored database from pre-quarantine snapshot; verified all 40 vouchers returned to `AVAILABLE` with zero data corruption.

---

## 5. Production Execution Runbook (Upon Operator Authorization)

Upon operator approval, the following exact procedure will be executed on the production VPS:

### Step 1: Pre-Execution WAL-Safe Backup
```bash
ssh -i /path/to/key root@139.190.99.196
cd /var/lib/biconnect
sqlite3 customer_vault.sqlite "PRAGMA wal_checkpoint(TRUNCATE);"
cp customer_vault.sqlite customer_vault_backup_pre_m20_1_quarantine_$(date +%Y%m%d_%H%M%S).sqlite
```

### Step 2: Atomic Quarantine SQL Transaction
```sql
BEGIN IMMEDIATE TRANSACTION;

-- 1. Verify exact target record exists and is untouched
SELECT inventory_id, package_code, status, code_hash 
FROM real_voucher_inventory 
WHERE inventory_id = 'INV-2883BB16AFAB';

-- 2. Transition record to QUARANTINED (only if currently AVAILABLE and code_hash matches)
UPDATE real_voucher_inventory
SET status = 'QUARANTINED',
    notes = COALESCE(notes || '; ', '') || 'M20.1 Quarantine: cloud voucher in use on hardware'
WHERE inventory_id = 'INV-2883BB16AFAB'
  AND status = 'AVAILABLE'
  AND code_hash = '3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4';

-- 3. Assert exactly one row was updated
-- In sqlite3 CLI: check changes() == 1

-- 4. Record immutable audit entry
INSERT INTO inventory_audit_ledger (
    ledger_id,
    inventory_id,
    package_code,
    action,
    before_status,
    after_status,
    order_id,
    operator_id,
    reason,
    created_at
) VALUES (
    'LEDGER-Q-' || hex(randomblob(6)),
    'INV-2883BB16AFAB',
    'BOT_7HARI_30GB',
    'QUARANTINE',
    'AVAILABLE',
    'QUARANTINED',
    NULL,
    'OP-ADMIN-M20-1-AUTHORIZED',
    'CLOUD_ALREADY_IN_USE',
    datetime('now')
);

COMMIT;
```

### Step 3: Post-Execution Verification
```bash
sqlite3 customer_vault.sqlite "SELECT status, COUNT(*) FROM real_voucher_inventory GROUP BY status;"
# Expected:
# AVAILABLE|39
# QUARANTINED|1

sqlite3 customer_vault.sqlite "SELECT action, before_status, after_status, reason FROM inventory_audit_ledger WHERE inventory_id = 'INV-2883BB16AFAB';"
# Expected:
# IMPORT|None|AVAILABLE|INITIAL_IMPORT
# QUARANTINE|AVAILABLE|QUARANTINED|CLOUD_ALREADY_IN_USE
```

### Step 4: Rollback Procedure (If Verification Fails)
```bash
sqlite3 customer_vault.sqlite "PRAGMA wal_checkpoint(TRUNCATE);"
cp customer_vault_backup_pre_m20_1_quarantine_*.sqlite customer_vault.sqlite
systemctl restart biconnect
```
