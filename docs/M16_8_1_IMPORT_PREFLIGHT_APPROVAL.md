# BICONNECT M16.8.1 — FINAL IMPORT PREFLIGHT APPROVAL REPORT

**Milestone:** M16.8.1 — Final Import Preflight Corrections  
**Previous Status:** `M16_8_PRODUCTION_IMPORT_GATE_READY`  
**Current Gate Status:** `M16_8_1_IMPORT_PREFLIGHT_VERIFIED — AWAITING_OPERATOR_APPROVAL`  
**Date:** 21 November 2026  
**Target Environments:** Local Vault (`.private/`), Production VPS (`139.190.99.196`)  

---

## 1. TASK 1 — 80 GB PRICE CONSISTENCY CORRECTION

Following operator directive, the pricing for `BOT_30HARI_80GB` has been corrected to ensure exact consistency across all layers:

- **Package Code:** `BOT_30HARI_80GB`
- **Ruijie User Group:** `BOT_30HARI_80GB`
- **Ruijie Group Price Field:** `80` (representing 80k IDR)
- **Customer Selling Price:** **`IDR 80,000` (`Rp 80.000`)** (corrected from earlier `85,000`)
- **Quota & Duration:** 80 GB (81,920 MB) / 30 Days (43,200 min) / 1 Device / 5 Mbps Up/Down

### Cross-System Verification
1. **Domain Model (`backend/app/domain/packages.py`):**
   Updated `BOT_30HARI_80GB` `price_idr=80000`.
2. **Readiness Test Suite (`backend/tests/test_bot_packages_readiness.py`):**
   Updated test matrices to validate `("BOT_30HARI_80GB", 80000, 81920, 43200, 1, 5, False)` $\rightarrow$ **4/4 PASS**.
3. **WhatsApp Customer Menus & Order Flow:**
   Dynamically reads `InternetPackage.price_idr` and formats as `Rp 80.000`.
4. **Order Snapshots & DOKU Checkout:**
   `OrderSnapshot.create_for_package()` attaches `price_idr=80000`, ensuring identical amount sent to DOKU QRIS generation.
5. **Historical Data Safety:**
   Zero historical orders or legacy customer vouchers were modified; historical orders maintain their original transaction snapshot.

---

## 2. TASK 2 — DIRECT LIVE PRODUCTION VPS DATABASE AUDIT

A direct, read-only audit of the production VPS was successfully executed via non-interactive SSH with Windows OpenSSH and the system `ssh-agent`:

**Command Invocation:** `C:\Windows\System32\OpenSSH\ssh.exe -o BatchMode=yes biconnectadmin@139.190.99.196`  
**Target Database:** `/var/lib/biconnect/customer_vault.sqlite`  

### Live VPS Inspection Findings
1. **Active Release Symlink:**
   `/opt/biconnect/releases/v2026.11.19-m16.2-20261119T105801Z-dd50333a47` (Release M16.2 active).
2. **Safety Settings (`/etc/biconnect/biconnect.env`):**
   - `BICONNECT_ENVIRONMENT = production`
   - `BICONNECT_API_CO_ID_MODE = MOCK`
   - `BICONNECT_DOKU_MODE = sandbox`
   - `BICONNECT_DOKU_PRODUCTION_ENABLED = false`
   - `BICONNECT_RUIJIE_MODE = mock`
   - `BICONNECT_STOP_SALE_ENABLED = true`
3. **Database Integrity (`PRAGMA integrity_check`):**
   Result: **`ok`** (Zero corrupted pages).
4. **Schema & Tables Present (16 Tables):**
   - Tables: `customer_orders`, `customer_sessions`, `customer_vouchers`, `device_unbind_requests`, `inbound_wamid_dedup`, `inventory_audit_ledger`, `notification_outbox`, `notification_preferences`, `real_voucher_inventory`, `refund_audit_ledger`, `reminders_sent_ledger`, `sqlite_sequence`, `voucher_attempt_logs`, `voucher_concurrency_locks`, `voucher_renewal_queue`, `worker_heartbeats`.
   - `real_voucher_inventory` Columns: `inventory_id`, `package_code`, `voucher_code`, `hotspot_password`, `code_ciphertext`, `code_hash`, `quota_mb`, `duration_minutes`, `max_devices`, `user_group_id`, `profile_id`, `status`, `assigned_order_id`, `assigned_phone`, `reserved_at`, `assigned_at`, `source_batch_id`, `created_at`, `notes`.
5. **Existing Stock & Reservations:**
   - `customer_orders`: **`0` rows**
   - `customer_vouchers`: **`0` rows**
   - `real_voucher_inventory`: **`0` rows**
6. **Pilot Fingerprint Collision Check:**
   Checked all 40 authentic pilot voucher codes against the VPS database:
   **`Total Pilot Voucher Collisions: 0`**.
7. **Backup Availability (`/var/backups/biconnect`):**
   - **`53` backup files found** with `.sqlite.gz` and `.sha256` checksums.
   - Automated daily snapshots confirmed active (`customer_vault_20261120_190001.sqlite.gz`, etc.).

---

## 3. TASK 3 — CLEAN PILOT INVENTORY INTEGRITY AUDIT

Verified against the original, authentic Ruijie Cloud export files (not the mutated isolated testing database):

- **Batch Identifier:** `PILOT-M16.7-20261120-B01`
- **Network Group ID:** `8141116` | **Operator:** `WAHYU`
- **Export Hashes (SHA-256):**
  - JSON: `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d`
  - CSV: `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a`
  - Manifest: `939ae78dfaf8b21e429ffb841e3d1e70480c4062a859111136824de05b35cc28`

### Distribution & Eligibility Matrix (40 Clean Vouchers)

| # | Package Code | Target Quota | Duration | Devices | Speed | Customer Price | Qty | Initial Import State |
|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | 2 GB | 8 Hours | 1 | 5 Mbps | Rp 5.000 | 4 | `AVAILABLE` |
| 2 | `BOT_1HARI_5GB` | 5 GB | 24 Hours | 1 | 5 Mbps | Rp 10.000 | 4 | `AVAILABLE` |
| 3 | `BOT_3HARI_15GB` | 15 GB | 3 Days | 1 | 5 Mbps | Rp 20.000 | 4 | `AVAILABLE` |
| 4 | `BOT_7HARI_30GB` | 30 GB | 7 Days | 1 | 5 Mbps | Rp 30.000 | 4 | `AVAILABLE` |
| 5 | `BOT_14HARI_50GB` | 50 GB | 14 Days | 1 | 5 Mbps | Rp 50.000 | 4 | `AVAILABLE` |
| 6 | `BOT_30HARI_80GB` | 80 GB | 30 Days | 1 | 5 Mbps | **Rp 80.000** | 4 | `AVAILABLE` |
| 7 | `BOT_30HARI_100GB` | 100 GB | 30 Days | 1 | 5 Mbps | Rp 100.000 | 4 | `AVAILABLE` |
| 8 | `BOT_30HARI_150GB_1HP`| 150 GB | 30 Days | 1 | 5 Mbps | Rp 135.000 | 4 | `AVAILABLE` |
| 9 | `BOT_2AKUN_150GB` | 150 GB | 30 Days | 2 (Shared) | 5 Mbps | Rp 150.000 | 4 | `AVAILABLE` |
| 10| `BOT_3AKUN_200GB` | 200 GB | 30 Days | 3 (Shared) | 5 Mbps | Rp 200.000 | 4 | `AVAILABLE` |
| **TOTAL** | **10 Groups** | — | — | — | — | — | **40** | **40 Clean Records** |

- **Unused & Unassigned:** All 40 vouchers have `0 MB` consumed on Ruijie Cloud.
- **Isolated Testing Separation:** The test database (`.private/pilot_isolated_vault.sqlite`) with test reservations is quarantined and will **NOT** be transferred to production.
- **Initial Ingestion State:** All 40 vouchers will be inserted fresh into production inventory as `AVAILABLE`, `unreserved`, `unassigned`, encrypted with AES-256-GCM, and hashed with HMAC-SHA256.

---

## 4. TASK 4 — SOFTWARE RELEASE & REGRESSION VERIFICATION

```
================================================================================
AUDITED REGRESSION TEST SUITE SUMMARY (101 TEST FILES):
  TOTAL TESTS EVALUATED : 1,155
  TOTAL TESTS EXECUTED  :   933
  TOTAL TESTS PASSED    :   933  (100.0% Pass Rate)
  TOTAL TESTS FAILED    :     0
  TOTAL TESTS ERRORED   :     0
  TOTAL TESTS SKIPPED   :   222  (Documented PostgreSQL Parity Tests)
================================================================================
```

### Subsystem Verification Highlights
- `test_bot_packages_readiness`: 4/4 PASS
- `test_independent_price_integrity`: 10/10 PASS
- `test_all_package_integrity`: 13/13 PASS
- `test_api_co_id_launcher`: 7/7 PASS
- `test_api_hardening`: 14/14 PASS
- `admin-dashboard`: 35/35 PASS, TypeScript strict 0 errors.
- `whatsapp-bot`: 7/7 PASS, TypeScript strict 0 errors.
- `inventory_cli.py preflight`: `READY_FOR_IMPORT` (0 internal / 0 DB duplicates).

---

## 5. TASK 5 — FINAL PRODUCTION IMPORT APPROVAL GATES

### Invariants Maintained
- `STOP_SALE=true` actively enforced.
- Ruijie integration: `MOCK` mode.
- WhatsApp messaging: `MOCK` mode.
- DOKU payment integration: `sandbox` mode.
- Emergency stop file: ACTIVE.

### Pre-Import Checklist for Operator Approval
1. [x] 80 GB price consistently updated to Rp 80.000 across all catalog models and tests.
2. [x] Direct live VPS SSH inspection verified (`PRAGMA integrity_check: ok`, 0 collisions).
3. [x] Authentic pilot batch integrity validated (SHA-256 confirmed, 40 unique clean vouchers).
4. [x] 101 backend test modules passing with 0 failures and 0 errors.
5. [x] Local and VPS databases unmutated (0 pilot vouchers imported).
6. [ ] **Operator Explicit Approval to Import:** Awaiting operator confirmation.

**Target Gate Determination:**  
`M16_8_1_IMPORT_PREFLIGHT_VERIFIED — AWAITING_OPERATOR_APPROVAL`
