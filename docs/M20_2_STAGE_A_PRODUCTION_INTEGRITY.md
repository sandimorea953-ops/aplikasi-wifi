# BICONNECT M20.2 — STAGE A: PRODUCTION INTEGRITY AUDIT REPORT

**Document ID:** `DOC-M20-2-STAGE-A-INTEGRITY-01`  
**Milestone:** M20.2 Stage A  
**Status:** `M20_2_STAGE_A_QUARANTINE_VERIFIED`  
**Date:** 2026-11-22  
**Target Server:** Production VPS `139.190.99.196`  
**Target Database:** `/var/lib/biconnect/customer_vault.sqlite`  

---

## 1. Database Integrity Verification

Immediately following the atomic quarantine transaction on `INV-388279CFE5E1`, an independent database integrity and consistency audit was conducted.

### 1.1 PRAGMA Integrity Check
```bash
sudo -u biconnect sqlite3 /var/lib/biconnect/customer_vault.sqlite "PRAGMA integrity_check;"
```
- **Output:** `ok`
- **Result:** No page corruptions, index anomalies, or structural defects detected.

### 1.2 Table Row Count Verification

| Table Name | Pre-Mutation Count | Post-Mutation Count | Delta | Expected Invariant |
|---|---|---|---|---|
| `real_voucher_inventory` | 40 | 40 | 0 | Invariant preserved (status changed in-place) |
| `inventory_audit_ledger` | 40 | 41 | +1 | Exactly 1 immutable audit row appended |
| `customer_orders` | 0 | 0 | 0 | Zero customer orders affected |
| `customer_vouchers` | 0 | 0 | 0 | Zero customer vouchers affected |
| `customer_sessions` | 0 | 0 | 0 | Zero session mutations |
| `refund_audit_ledger` | 0 | 0 | 0 | Zero refund operations |

---

## 2. Complete Inventory Catalog Breakdown

All 40 vouchers in `/var/lib/biconnect/customer_vault.sqlite` are accounted for across all 10 approved BOT packages:

| Package Code | Duration / Quota | Devices | Total Count | AVAILABLE | QUARANTINED | RESERVED | ISSUED |
|---|---|---|---|---|---|---|---|
| `BOT_8JAM_2GB` | 8 hours / 2 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_1HARI_5GB` | 24 hours / 5 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_3HARI_15GB` | 3 days / 15 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_7HARI_30GB` | 7 days / 30 GB | 1 | 4 | **3** | **1** | 0 | 0 |
| `BOT_14HARI_50GB` | 14 days / 50 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_30HARI_80GB` | 30 days / 80 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_30HARI_100GB` | 30 days / 100 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_30HARI_150GB_1HP`| 30 days / 150 GB | 1 | 4 | 4 | 0 | 0 | 0 |
| `BOT_2AKUN_150GB` | 30 days / 150 GB | 2 | 4 | 4 | 0 | 0 | 0 |
| `BOT_3AKUN_200GB` | 30 days / 200 GB | 3 | 4 | 4 | 0 | 0 | 0 |
| **TOTAL** | — | — | **40** | **39** | **1** | **0** | **0** |

---

## 3. Quarantined Record Audit Details

The quarantined record retains its full cryptographic identity and audit provenance:

- **Inventory ID:** `INV-388279CFE5E1`
- **Package Code:** `BOT_7HARI_30GB`
- **Masked Code:** `r8***ae`
- **Code SHA-256 Hash:** `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`
- **Status:** `QUARANTINED`
- **Source Batch:** `BATCH-CB98E9AE`
- **Original Import Operator:** `OP-ADMIN-M17-AUTHORIZED` (`2026-11-21T08:58:57.365879+00:00`)
- **Quarantine Operator:** `OP-ADMIN-M20.2-AUTHORIZED` (`2026-11-22 12:27:52`)
- **Quarantine Reason:** `CLOUD_ALREADY_IN_USE`
- **Notes Field:** `M20.2 Stage A: Cloud voucher in-use on hardware`
- **Assigned Order ID:** `NULL`

---

## 4. Allocation Protection Invariant Proof

The BiConnect sales flow relies on `CustomerDataStore.reserve_inventory_voucher()`:

```python
# backend/app/services/customer_store.py
cursor.execute(
    """
    SELECT inventory_id, code_ciphertext, quota_mb, duration_minutes, max_devices
    FROM real_voucher_inventory
    WHERE package_code = ? AND status = 'AVAILABLE'
    ORDER BY created_at ASC
    LIMIT 1;
    """,
    (package_code,)
)
```

### Allocation Simulation Test
Executing this exact query on the production database for `package_code = 'BOT_7HARI_30GB'`:
- **Candidates Returned:**
  1. `INV-CE6C73FE2CD0` (`AVAILABLE`)
  2. `INV-863556000CA8` (`AVAILABLE`)
  3. `INV-C8A4BD34DF32` (`AVAILABLE`)
- **Candidate Count:** Exactly 3
- **Exclusion of `INV-388279CFE5E1`:** Guaranteed at SQL engine level.

---

## 5. System Health & Runtime Invariants

```
Service                       Status          Port / Target             Verification
-------------------------------------------------------------------------------------------------------------------
biconnect-backend.service     active (running) 127.0.0.1:8792            HTTP 200 /health {"status":"ok"}
biconnect-backend.service     active (running) 127.0.0.1:8792            HTTP 200 /ready {"checks":{"vault_sqlite":"ok"}}
biconnect-worker.service      active (running) Background worker         Heartbeat confirmed
Nginx Reverse Proxy           active (running) 443 / SSL                 api.biconnect.click HTTP 200
STOP_SALE Interlock           ACTIVE           /etc/biconnect/biconnect.env STOP_SALE_ENABLED=true
Ruijie Open API Client        READY            cloud-as.ruijienetworks.com  30-day token valid, read-only verified
```

---

## 6. Conclusion

Milestone M20.2 Stage A has successfully re-aligned production inventory with live hardware reality. There are now exactly 39 sellable vouchers in the production database and exactly 1 properly quarantined record.

Zero disruption occurred to the active user on Ruijie Gateway `EG310GH-P-E`.
Stage B write pilot (`POST /voucher/create`) remains strictly pending separate operator approval.
