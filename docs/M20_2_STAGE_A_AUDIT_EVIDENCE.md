# BICONNECT M20.2 — STAGE A: IMMUTABLE AUDIT EVIDENCE

**Document ID:** `DOC-M20-2-STAGE-A-AUDIT-01`  
**Milestone:** M20.2 Stage A  
**Status:** `M20_2_STAGE_A_QUARANTINE_VERIFIED`  
**Date:** 2026-11-22  
**Target Server:** Production VPS `139.190.99.196`  
**Database:** `/var/lib/biconnect/customer_vault.sqlite`  

---

## 1. Forensic Resolution of Staging vs Production Inventory IDs

A critical discrepancy was investigated and resolved before executing Stage A:

- **Staging / Test ID:** `INV-2883BB16AFAB` was generated during offline isolated staging in local file `.private/pilot_isolated_vault.sqlite`. It never existed in production SQLite.
- **Production ID:** `INV-388279CFE5E1` is the authentic record in production SQLite `/var/lib/biconnect/customer_vault.sqlite` that carries the cryptographic hash `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4` and masked code `r8***ae`.
- **Operator Authorization:** The operator explicitly confirmed and authorized targeting `INV-388279CFE5E1` for production quarantine.

---

## 2. Immutable Audit Ledger Evidence

The table `inventory_audit_ledger` preserves the entire operational lifecycle of `INV-388279CFE5E1`:

### 2.1 Complete Ledger History for `INV-388279CFE5E1`

```sql
SELECT ledger_id, inventory_id, package_code, action, before_status, after_status, operator_id, reason, created_at
FROM inventory_audit_ledger
WHERE inventory_id = 'INV-388279CFE5E1'
ORDER BY created_at ASC;
```

#### Entry 1: Authorized M17 Production Import
- **Ledger ID:** `LED-571F560AE3F2`
- **Inventory ID:** `INV-388279CFE5E1`
- **Package Code:** `BOT_7HARI_30GB`
- **Action:** `IMPORT`
- **Before Status:** `NULL`
- **After Status:** `AVAILABLE`
- **Operator ID:** `OP-ADMIN-M17-AUTHORIZED`
- **Reason:** `BATCH_IMPORT`
- **Created At:** `2026-11-21T08:58:57.365879+00:00`

#### Entry 2: Authorized M20.2 Stage A Quarantine
- **Ledger ID:** `LED-Q-40D36C99352A`
- **Inventory ID:** `INV-388279CFE5E1`
- **Package Code:** `BOT_7HARI_30GB`
- **Action:** `QUARANTINE`
- **Before Status:** `AVAILABLE`
- **After Status:** `QUARANTINED`
- **Operator ID:** `OP-ADMIN-M20.2-AUTHORIZED`
- **Reason:** `CLOUD_ALREADY_IN_USE`
- **Created At:** `2026-11-22 12:27:52`

---

## 3. Ruijie Cloud Live Telemetry Evidence

Evidence captured directly from Ruijie Cloud Open API (`GET /service/api/open/auth/voucher/getList/8141116`) during Stage A execution confirms the voucher remains live, valid, and serving traffic on hardware:

```json
{
  "uuid": "f152e95ddaa841899c59dbb09a5125e3",
  "tenantId": "UCZbyokCQcxpACFggXKAbCnmsiCeRmOx",
  "voucherCode": "r8***ae",
  "packageName": "BOT_7HARI_30GB",
  "userGroupId": 741679,
  "userGroupName": "BOT_7HARI_30GB",
  "profileId": "45472609227312587331892947510437",
  "status": 2,
  "statusMeaning": "IN_USE",
  "currentClients": 1,
  "quota": 30720.0,
  "usedQuota": 2981.0,
  "timePeriod": 10080,
  "usedTime": 1721,
  "firstName": "PILOT-M16.7-20261120-BOT_7HARI_30GB-B01",
  "disableStatus": 0,
  "loginTime": 1795246949000,
  "expiryTime": 1795851749000
}
```

### Telemetry Findings:
1. **Network Continuity:** Active client traffic continued uninterrupted throughout the database operation (`usedQuota` increased to 2981.0 MB).
2. **Zero Involuntary Disconnections:** No API commands were issued to kick, unbind, or disable the client session.
3. **Cloud Voucher Intact:** The voucher exists on Ruijie Cloud and has not been deleted or corrupted.

---

## 4. Pre-Mutation Backup Provenance

- **Backup Command:**
  ```bash
  sudo -u biconnect sqlite3 /var/lib/biconnect/customer_vault.sqlite "PRAGMA wal_checkpoint(TRUNCATE);"
  sudo -n cp /var/lib/biconnect/customer_vault.sqlite /var/backups/biconnect/customer_vault_pre_m20_2_stage_a_20261122_122645.sqlite
  ```
- **Backup File Location:** `/var/backups/biconnect/customer_vault_pre_m20_2_stage_a_20261122_122645.sqlite`
- **Backup File Size:** 233,472 bytes
- **Backup SHA-256 Checksum:** `51b6f814a75cffb992c1f9ccdadc7ae90fa76ab0125e44141b02d64920d9292b`
- **Isolated Restore Verification:** Executed on `/tmp/restore_drill_m20_2_20261122_122645.sqlite`; verified integrity (`ok`) and row count (`40 AVAILABLE`) prior to mutation.

---

## 5. Post-Mutation State Evidence

```sql
-- Inventory Count by Status
sqlite> SELECT status, count(*) FROM real_voucher_inventory GROUP BY status;
AVAILABLE|39
QUARANTINED|1

-- Total Inventory Rows
sqlite> SELECT count(*) FROM real_voucher_inventory;
40

-- BOT_7HARI_30GB Breakdown
sqlite> SELECT package_code, status, count(*) FROM real_voucher_inventory WHERE package_code = 'BOT_7HARI_30GB' GROUP BY package_code, status;
BOT_7HARI_30GB|AVAILABLE|3
BOT_7HARI_30GB|QUARANTINED|1

-- Audit Ledger Count
sqlite> SELECT count(*) FROM inventory_audit_ledger;
41

-- Target Row Details
sqlite> SELECT inventory_id, package_code, status, notes FROM real_voucher_inventory WHERE inventory_id = 'INV-388279CFE5E1';
INV-388279CFE5E1|BOT_7HARI_30GB|QUARANTINED|M20.2 Stage A: Cloud voucher in-use on hardware
```

---

## 6. Verdict & Approvals

- **Stage A Quarantine:** `VERIFIED_COMPLETE`
- **Approval Gate A:** Closed and documented (`OP-ADMIN-M20.2-AUTHORIZED`).
- **Approval Gate B:** **OPEN / PENDING OPERATOR AUTHORIZATION**.
- **Stage B Cloud Write Pilot:** Zero requests executed.
- **Overall Target Verdict:** `M20_2_STAGE_A_QUARANTINE_VERIFIED — STAGE_B_WRITE_APPROVAL_PENDING`.
