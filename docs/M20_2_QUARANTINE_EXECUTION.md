# BICONNECT M20.2 — STAGE A: PRODUCTION VOUCHER QUARANTINE SPECIFICATION & EXECUTION RUNBOOK

**Document ID:** `DOC-M20-2-QUARANTINE-EXECUTION-01`  
**Milestone:** M20.2  
**Status:** `M20_2_WAITING_QUARANTINE_APPROVAL`  
**Date:** 2026-11-22  
**Workstream:** WS33  
**Target Record:** `INV-2883BB16AFAB`  
**Target Database:** `/var/lib/biconnect/customer_vault.sqlite` (Production VPS: `139.190.99.196`)  

---

## 1. Executive Summary

In Milestone M20.2 Stage A, all pre-mutation verifications for the atomic quarantine of stale voucher `INV-2883BB16AFAB` have been completed.

In strict adherence to **APPROVAL GATE A**, **zero mutations have been applied to the production SQLite database**. This document details the identity confirmation, customer ownership audit, schema validation, backup drill, allocation path analysis, and the conditional single-record transaction ready for execution upon explicit operator approval.

---

## 2. Pre-Mutation Identity & Telemetry Verification

### 2.1 Target Record Cryptographic Identity
- **Inventory ID:** `INV-2883BB16AFAB`
- **Package Code:** `BOT_7HARI_30GB`
- **Batch ID:** `BATCH-CB98E9AE` (Source batch: `PILOT-M16.7-20261120-BOT_7HARI_30GB-B01`)
- **Voucher Code SHA-256 Hash:** `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`
- **Database Status:** `AVAILABLE`

### 2.2 Live Provider Telemetry (Ruijie Cloud Gateway `EG310GH-P-E`)
Telemetry captured directly from Ruijie Cloud Open API (`GET /voucher/getList/8141116?userGroupId=741679`):
- **Provider UUID:** `f152e95ddaa841899c59dbb09a5125e3`
- **Masked Code:** `r8***ae`
- **Application Status:** `"2"` (`IN_USE`)
- **Current Active Clients:** `1`
- **Cumulative Consumed Quota:** `2935.0 MB` (active network traffic confirmed)
- **Active Hardware Lease:** Gateway `EG310GH-P-E`

### 2.3 Customer Ownership Conflict Audit
- **Customer Orders Linked:** `0` (Verified `assigned_order_id IS NULL`)
- **Customer Vouchers Linked:** `0`
- **Customer Transaction Impact:** `0% (Zero)`
- No customer has purchased or been assigned this voucher code in BiConnect history.

---

## 3. Schema Invariants & Allocation Exclusion Proof

### 3.1 Table Schema Validation
1. **`real_voucher_inventory`:**
   ```sql
   CREATE TABLE real_voucher_inventory (
       inventory_id TEXT PRIMARY KEY,
       package_code TEXT NOT NULL,
       voucher_code TEXT NOT NULL UNIQUE,
       hotspot_password TEXT,
       code_ciphertext TEXT NOT NULL,
       code_hash TEXT NOT NULL UNIQUE,
       quota_mb INTEGER NOT NULL,
       duration_minutes INTEGER NOT NULL,
       max_devices INTEGER NOT NULL,
       user_group_id INTEGER,
       profile_id TEXT,
       status TEXT NOT NULL,
       assigned_order_id TEXT,
       assigned_phone TEXT,
       reserved_at TEXT,
       assigned_at TEXT,
       source_batch_id TEXT,
       created_at TEXT NOT NULL,
       notes TEXT
   );
   ```
   > [!NOTE]
   > The schema does **not** contain an `updated_at` column. Status updates must modify `status` and append details into `notes`.

2. **`inventory_audit_ledger`:**
   ```sql
   CREATE TABLE inventory_audit_ledger (
       ledger_id TEXT PRIMARY KEY,
       inventory_id TEXT NOT NULL,
       package_code TEXT NOT NULL,
       action TEXT NOT NULL,
       before_status TEXT,
       after_status TEXT NOT NULL,
       order_id TEXT,
       operator_id TEXT,
       reason TEXT,
       created_at TEXT NOT NULL
   );
   ```

### 3.2 Allocation Path Exclusion Proof
An audit of `CustomerDataStore.reserve_inventory_voucher()` confirmed:
```python
SELECT inventory_id FROM real_voucher_inventory
WHERE package_code = ? AND status = 'AVAILABLE'
ORDER BY created_at ASC
LIMIT 1
```
And the atomic update predicate:
```python
UPDATE real_voucher_inventory
SET status = 'RESERVED', assigned_order_id = ?, assigned_phone = ?, reserved_at = ?
WHERE inventory_id = ? AND status = 'AVAILABLE'
```
Any record with `status = 'QUARANTINED'` is strictly filtered out by the database engine. It can never be selected for reservation, payment, or customer delivery.

---

## 4. Conditional Atomic Transaction Runbook (For Operator Authorization)

Upon operator approval at **APPROVAL GATE A**, the following atomic transaction will be executed:

### Step 1: Pre-Execution WAL Checkpoint & Backup
```bash
cd /var/lib/biconnect
sqlite3 customer_vault.sqlite "PRAGMA wal_checkpoint(TRUNCATE);"
cp customer_vault.sqlite /var/backups/biconnect/customer_vault_pre_quarantine_$(date +%Y%m%d_%H%M%S).sqlite
```

### Step 2: Atomic Conditional SQL Transaction
```sql
BEGIN IMMEDIATE TRANSACTION;

-- 1. Conditional update requiring EXACT inventory_id, code_hash, and AVAILABLE status
UPDATE real_voucher_inventory
SET status = 'QUARANTINED',
    notes = COALESCE(notes || '; ', '') || 'M20.2 Quarantine: Cloud voucher in-use on hardware'
WHERE inventory_id = 'INV-2883BB16AFAB'
  AND status = 'AVAILABLE'
  AND code_hash = '3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4'
  AND assigned_order_id IS NULL;

-- 2. Verify exactly 1 row affected (if 0, ROLLBACK)

-- 3. Insert immutable audit trail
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
    'LED-Q-' || hex(randomblob(6)),
    'INV-2883BB16AFAB',
    'BOT_7HARI_30GB',
    'QUARANTINE',
    'AVAILABLE',
    'QUARANTINED',
    NULL,
    'OP-OPERATOR-M20.2-AUTHORIZED',
    'CLOUD_ALREADY_IN_USE',
    datetime('now')
);

COMMIT;
```

### Step 3: Post-Quarantine Invariant Verification
```bash
sqlite3 customer_vault.sqlite "PRAGMA integrity_check;"
# Expected: ok

sqlite3 customer_vault.sqlite "SELECT status, count(*) FROM real_voucher_inventory GROUP BY status;"
# Expected:
# AVAILABLE|39
# QUARANTINED|1

sqlite3 customer_vault.sqlite "SELECT count(*) FROM real_voucher_inventory;"
# Expected: 40

sqlite3 customer_vault.sqlite "SELECT package_code, status, count(*) FROM real_voucher_inventory GROUP BY package_code, status;"
# Expected: 4 AVAILABLE for 9 packages; 3 AVAILABLE + 1 QUARANTINED for BOT_7HARI_30GB.
```

---

## 5. Approval Gate A Status

- **Status:** `M20_2_WAITING_QUARANTINE_APPROVAL`
- **Mutations Performed:** `0 (Zero)`
- **Safety Flags:** `STOP_SALE=true`, Emergency Stop `ACTIVE`.
- **Next Step:** Awaiting explicit operator authorization to execute the Stage A quarantine transaction.
