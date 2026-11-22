# BICONNECT M20 — POST-DELETION INVENTORY SAFETY & RECONCILIATION

**Document ID:** `DOC-M20-INVENTORY-SAFETY-01`  
**Milestone:** M20  
**Status:** BLOCKED — OPERATOR RECONCILIATION REQUIRED  
**Date:** 2026-11-22  
**Target Record:** `INV-2883BB16AFAB` (`BOT_7HARI_30GB`)  
**Target Provider UUID:** `f152e95ddaa841899c59dbb09a5125e3`  

---

## 1. Context & Operational Finding

Under Milestone M20, the operator reported having manually deleted the previously activated `BOT_7HARI_30GB` voucher from the Ruijie Cloud dashboard.

A comprehensive telemetric audit was performed against the live provider API (`GET /service/api/open/auth/voucher/getList/8141116?userGroupId=741679`) and local production databases.

### Live Telemetry Findings:

1. **Provider UUID `f152e95ddaa841899c59dbb09a5125e3` is STILL ACTIVE in Ruijie Cloud:**
   - Provider Status: `"2"` (`IN_USE`)
   - Online Clients: `1`
   - Traffic Consumed: `2,507.0 MB` (out of 30,720.0 MB)
   - Online Minutes: `1,566 min` (out of 10,080 min)
   - Total Vouchers in Group 741679: Still `4` vouchers (expected: 3 if 1 was deleted).
2. **Analysis of Deletion Discrepancy:**
   - The manual deletion in Ruijie Cloud console was either:
     a) Applied to a different voucher record.
     b) Refused or deferred by Ruijie Cloud because a client MAC is currently actively connected and passing traffic (`currentClients: 1`). Ruijie Cloud gateways enforce an active session lock on vouchers currently in use.
     c) Not committed / saved in the web console.
3. **Production Database Vault Status:**
   - In `/var/lib/biconnect/customer_vault.sqlite` on the VPS, `INV-2883BB16AFAB` remains in status `AVAILABLE` from the initial M17 offline batch import.
   - It has not been updated to `QUARANTINED` because the operator explicitly instructed that production database mutations require separate explicit authorization.

---

## 2. Inventory Safety Policy: "Fail-Closed"

Under the invariant **"Locally AVAILABLE != Safe to Sell"**:
- A voucher cannot be sold if its real provider status is `IN_USE`, `EXPIRED`, or `DELETED`.
- A voucher cannot be sold if it is missing from Ruijie Cloud.
- A write pilot cannot create new vouchers if the baseline inventory contains un-reconciled discrepancies.

Therefore, the M20 write pilot **halted cleanly** prior to issuing any write request.

---

## 3. Atomic Reconciliation Plan (Awaiting Authorization)

Once the operator terminates the active session on hardware and confirms deletion in Ruijie Cloud, the following atomic reconciliation will be executed:

```sql
-- STEP 1: Verify current state
SELECT inventory_id, package_code, status 
FROM real_voucher_inventory 
WHERE inventory_id = 'INV-2883BB16AFAB';

-- STEP 2: Atomic quarantine mutation
UPDATE real_voucher_inventory 
SET status = 'QUARANTINED', 
    updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE inventory_id = 'INV-2883BB16AFAB' 
  AND status = 'AVAILABLE';

-- STEP 3: Record audit ledger entry
INSERT INTO inventory_audit_ledger (
    ledger_id, inventory_id, package_code, action, previous_status, new_status, order_id, operator_id, reason, created_at
) VALUES (
    'LED-' || upper(hex(randomblob(6))),
    'INV-2883BB16AFAB',
    'BOT_7HARI_30GB',
    'QUARANTINE',
    'AVAILABLE',
    'QUARANTINED',
    NULL,
    'OP-ADMIN',
    'CLOUD_ALREADY_IN_USE_AND_MANUAL_DELETE_PENDING',
    strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
);
```

### Expected Post-Reconciliation State:
- **Historical Records:** 40
- **Eligible AVAILABLE:** 39
- **QUARANTINED / Excluded:** 1 (`INV-2883BB16AFAB`)
- **RESERVED:** 0
- **ISSUED:** 0
