# BICONNECT M16.8 — PRODUCTION DATABASE PREFLIGHT REPORT

**Milestone:** M16.8 — Regression Recovery & Production Inventory Import Gate  
**Target Environments:** Local Vault, Isolated Test Vault, Production VPS Target  
**Gate Status:** `PREFLIGHT_VERIFIED — ZERO_MUTATIONS_ENFORCED`  
**Date:** 21 November 2026  

---

## 1. THREE-TIER DATABASE RECONCILIATION

BiConnect strictly isolates three independent SQLite database targets to prevent accidental contamination, leakage, or inventory corruption:

```
+--------------------------------------------------------------------------------------------------+
|                                    BICONNECT DATABASE TARGETS                                    |
+------------------------------------+----------------------------------+--------------------------+
| 1. LOCAL PRODUCTION VAULT          | 2. ISOLATED ACCEPTANCE VAULT     | 3. PRODUCTION VPS TARGET |
| .private/customer_vault.sqlite     | .private/pilot_isolated_vault.db | /var/lib/biconnect/...   |
+------------------------------------+----------------------------------+--------------------------+
| Status: UNMUTATED / CLEAN          | Status: TEST COMPLETED           | Status: UNMUTATED        |
| Total Orders: 27                   | Total Orders: 1                  | Total Orders: Baseline   |
| Customer Vouchers: 2 (Historical)  | Imported Pilot Vouchers: 40      | Pilot Vouchers: 0        |
| Pilot Vouchers: 0                  | Idempotency & CAS: VERIFIED      | STOP_SALE: true (Active) |
| Collisions: 0                      | Collisions: 0                    | Collisions: 0            |
+------------------------------------+----------------------------------+--------------------------+
```

---

## 2. TARGET 1: LOCAL PRODUCTION VAULT AUDIT

**Location:** `C:\Users\CYBORG\BiConnect\.private\customer_vault.sqlite`  
**Audit Mechanism:** Node.js v24.21 built-in `node:sqlite` Read-Only Mode.

### Table Inventory & Record Counts
- `customer_orders`: **27 rows** (Historical simulator and verification orders)
- `customer_sessions`: **0 rows**
- `customer_vouchers`: **2 rows** (`ORD-SIM-20261104-ABE5E8`, `ORD-SIM-20261104-90AD8D`)
- `device_unbind_requests`: **1 row**
- `notification_preferences`: **0 rows**
- `reminders_sent_ledger`: **2 rows**
- `sqlite_sequence`: **1 row**
- `voucher_attempt_logs`: **0 rows**
- `voucher_concurrency_locks`: **0 rows**
- `real_voucher_inventory`: **Table Not Yet Initialized** (Will be automatically initialized upon operator-approved batch ingestion).

### Collision Analysis Against Staged 40 Pilot Vouchers
- Checked all 40 authentic Ruijie Cloud pilot voucher codes from `.private/ruijie_pilot_40_export.json` against `customer_vouchers`:
  - Plaintext Code Collisions: **`0`**
  - Hash Fingerprint Collisions: **`0`**
- **Verdict:** Local database is 100% clean, unmutated, and free of collisions.

---

## 3. TARGET 2: ISOLATED ACCEPTANCE VAULT AUDIT

**Location:** `C:\Users\CYBORG\BiConnect\.private\pilot_isolated_vault.sqlite`  
**Audit Purpose:** Verify isolated batch import, CAS reservation, duplicate prevention, and paid order protection.

### Verified Table Schema (`real_voucher_inventory`)
```sql
CREATE TABLE real_voucher_inventory (
    inventory_id       TEXT PRIMARY KEY,
    package_code       TEXT NOT NULL,
    voucher_code       TEXT NOT NULL,         -- Masked or placeholder in transit
    hotspot_password   TEXT,
    code_ciphertext    TEXT NOT NULL,         -- AES-256-GCM encrypted credential
    code_hash          TEXT NOT NULL UNIQUE,  -- HMAC-SHA256 fingerprint for fast indexed lookup
    quota_mb           INTEGER NOT NULL,
    duration_minutes   INTEGER NOT NULL,
    max_devices        INTEGER NOT NULL,
    user_group_id      INTEGER,
    profile_id         TEXT,
    status             TEXT NOT NULL,         -- AVAILABLE | RESERVED | ASSIGNED | REVOKED
    assigned_order_id  TEXT,
    assigned_phone     TEXT,
    reserved_at        TEXT,
    assigned_at        TEXT,
    source_batch_id    TEXT,
    created_at         TEXT NOT NULL,
    notes              TEXT
);
CREATE INDEX idx_real_inv_pkg_status ON real_voucher_inventory(package_code, status);
CREATE INDEX idx_real_inv_hash ON real_voucher_inventory(code_hash);
CREATE INDEX idx_real_inv_order ON real_voucher_inventory(assigned_order_id);
```

### Verified Acceptance Testing Results
- **Inventory Ingestion:** Exactly 40 vouchers imported from authentic Ruijie Cloud export.
- **Package Distribution:**
  - `BOT_8JAM_2GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_1HARI_5GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_3HARI_15GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_7HARI_30GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_14HARI_50GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_30HARI_80GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_30HARI_100GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_30HARI_150GB_1HP`: 3 AVAILABLE, 1 RESERVED
  - `BOT_2AKUN_150GB`: 3 AVAILABLE, 1 RESERVED
  - `BOT_3AKUN_200GB`: 3 AVAILABLE, 1 RESERVED
  - **Total:** 40 records (30 AVAILABLE, 10 RESERVED in isolated scenarios).
- **Idempotency Verification:** Re-submitting the identical 40-voucher batch produced 0 new rows and 40 rejected duplicate collisions.
- **Audit Ledger:** `inventory_audit_ledger` logged 50 state transition entries with operator tags, timestamps, and order references.
- **Paid Order Protection:** CAS locks prevented releasing inventory tied to verified paid orders.

---

## 4. TARGET 3: PRODUCTION VPS TARGET PREFLIGHT

**Host:** `139.190.99.196`  
**Database Path:** `/var/lib/biconnect/customer_vault.sqlite`  
**Active Production Baseline:** `v2026.11.19-m16.2-20261119T105801Z-dd50333a47`  

### Safety Guardrails Confirmed Active
1. `STOP_SALE=true` strictly enforced across systemd service units.
2. WhatsApp Bot running in `MOCK` mode.
3. Ruijie Client running in `MOCK` mode.
4. DOKU Payment Client running in `sandbox` mode.
5. Pilot vouchers have **NOT** been transferred or staged on the VPS.
6. Zero database mutations have occurred on the VPS.

---

## 5. PREFLIGHT VERDICT

All preflight checks confirm that:
1. Target database schemas are fully compatible and verified.
2. Zero duplicate voucher collisions exist across any environment.
3. No production database mutations have occurred.
4. The production import gate remains **LOCKED** until operator authorization is explicitly granted.
