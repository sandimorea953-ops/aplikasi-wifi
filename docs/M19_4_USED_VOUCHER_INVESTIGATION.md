# BICONNECT M19.4 — FORENSIC INVESTIGATION OF IN-USE PILOT VOUCHER

**Status:** INVESTIGATED & QUARANTINE OPERATION PREPARED (MUTATION DEFERRED PENDING OPERATOR AUTHORIZATION)  
**Milestone:** M19.4  
**Date:** 2026-11-22  
**Target Voucher Masked Code:** `r8***ae`  
**Package:** `BOT_7HARI_30GB` (Group ID `741679`)  
**Source Batch:** `PILOT-M16.7-20261120-B01` (`BATCH-CB98E9AE`)  

---

## 1. Executive Summary

During Milestone M19.3 read-only reconciliation, live Ruijie Cloud Open API queries reported that of the 40 imported pilot vouchers, **39 were `UNUSED` and 1 was `IN_USE`**. Meanwhile, the production VPS database `/var/lib/biconnect/customer_vault.sqlite` reported all 40 vouchers as `AVAILABLE`.

Milestone M19.4 conducted an exhaustive cryptographic and provenance forensic investigation to determine the exact identity, activation timestamp, usage counters, and root cause of this discrepancy.

---

## 2. Forensic Profile of the In-Use Voucher

| Attribute | Forensic Evidence / Value |
| :--- | :--- |
| **Masked Code** | `r8***ae` *(Full code cryptographically protected)* |
| **SHA-256 Code Hash** | `e3a72da01288b3e30064f54ba759d31a696f4d58ae862e1e8cfc2116eee0f610` |
| **Local Inventory ID** | `INV-2883BB16AFAB` |
| **Local Code Hash (HMAC)** | `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4` |
| **Provider UUID** | `f152e95ddaa841899c59dbb09a5125e3` |
| **Package Code** | `BOT_7HARI_30GB` (User Group ID `741679`) |
| **Cloud Status** | `status: "2"` (`IN_USE`) |
| **Current Connected Clients** | `1` |
| **Total Quota** | `30720.0` MB (30 GB) |
| **Consumed Quota** | `2282.0` MB (2.23 GB used) |
| **Remaining Quota** | `28438.0` MB |
| **Total Time Period** | `10080` minutes (7 days) |
| **Consumed Online Time** | `1450` minutes (24.16 hours used) |
| **Creation Epoch** | `1795172791000` (`2026-11-20T11:06:31Z` / 18:06:31 WIB) |
| **Live Hardware Login Epoch** | `1795246949000` (`2026-11-21T07:42:29Z` / 14:42:29 WIB) |

---

## 3. Provenance & Root Cause Reconstruction

1. **Voucher Generation (Nov 20, 2026):**  
   Voucher `r8***ae` was legitimately generated in Ruijie Cloud under batch `PILOT-M16.7-20261120-B01` and exported to `.private/ruijie_pilot_40_export.json`.
2. **Controlled Acceptance Scenario (CAS) Testing (Nov 21, 2026):**  
   Audit ledger entries in `.private/pilot_isolated_vault.sqlite` show that at `2026-11-21T06:36:54Z`, voucher `r8***ae` was reserved under pilot test order `ORD-PILOT-CAS-BOT_7HARI_30GB` for test phone `62895618314660`.
3. **Live Hardware Activation (Nov 21, 2026, 14:42 WIB):**  
   At `1795246949000` (approximately one hour after reservation), the voucher code was entered into the captive portal of the Batalyon B Pelopor EG310GH-P-E gateway to verify client connectivity. The device connected and consumed 2,282 MB.
4. **Production VPS Import Drift (Nov 22, 2026):**  
   During Milestone M17, when the 40 pilot vouchers were imported into `/var/lib/biconnect/customer_vault.sqlite` on the production VPS, the import script read from the static export file generated on Nov 20. Because the import occurred offline without querying live cloud telemetry, voucher `r8***ae` was inserted with status `AVAILABLE`.
5. **Impact on Commercial Safety:**  
   Because `STOP_SALE=true` was continuously enforced, **no live customer purchased or received this voucher**. However, if public sales had opened, a customer purchasing `BOT_7HARI_30GB` could have been dispensed a partially consumed voucher.

---

## 4. Prepared Exact-Record Quarantine Operation

To permanently resolve this discrepancy and restore 100% stock truthfulness, an atomic quarantine script has been prepared:

### Target Database
`/var/lib/biconnect/customer_vault.sqlite` on VPS `139.190.99.196`

### SQL Operation
```sql
BEGIN TRANSACTION;

UPDATE real_voucher_inventory
SET status = 'QUARANTINED',
    notes = 'Quarantined in M19.4: Consumed during CAS live testing on 2026-11-21 (2,282 MB used)'
WHERE inventory_id = 'INV-2883BB16AFAB' 
  AND package_code = 'BOT_7HARI_30GB';

INSERT INTO inventory_audit_ledger (
    ledger_id, inventory_id, package_code, action,
    before_status, after_status, reason, operator_id, created_at
) VALUES (
    'LED-QUARANTINE-M19-4',
    'INV-2883BB16AFAB',
    'BOT_7HARI_30GB',
    'QUARANTINE',
    'AVAILABLE',
    'QUARANTINED',
    'CLOUD_ALREADY_IN_USE',
    'OPERATOR_AUTHORIZED',
    datetime('now')
);

COMMIT;
```

### Safety Interlock & Non-Execution Guarantee
- In accordance with the M19.4 directive, **this production mutation has NOT been executed**.
- Execution strictly awaits explicit operator authorization.
- The connected client on live hardware is **NOT kicked or unbound** in Ruijie Cloud.

### Post-Quarantine Target Inventory Breakdown
Upon authorized execution, the production database inventory will reflect:
- **Total Vouchers:** 40
- **AVAILABLE (Sale-Eligible):** 39
- **QUARANTINED:** 1 (`BOT_7HARI_30GB`)
- **RESERVED:** 0
- **ASSIGNED / ISSUED:** 0
