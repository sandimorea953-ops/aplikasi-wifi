# BICONNECT M16.9 — PRODUCTION ALIGNMENT & PRE-IMPORT VERIFICATION REPORT

**Milestone:** M16.9 (Final Production Alignment Before Pilot Import)  
**Execution Timestamp:** 2026-11-21T08:46:00Z (15:46 WIB)  
**Target Host:** Ubuntu 24.04 VPS (`139.190.99.196`)  
**Production Database Target:** `/var/lib/biconnect/customer_vault.sqlite`  
**Active Production Release:** `v2026.11.21-m16.9-20261121T083859Z-99b86e0e48`  
**Rollback Target Release:** `v2026.11.19-m16.2-20261119T105801Z-dd50333a47`  
**Audited Backend Regression Suite:** 1,155 evaluated, 933 run, **933 PASS, 0 FAIL, 0 ERROR, 222 SKIP (100% pass rate)**  
**Frontend Unit Test Suite:** **35 PASS, 0 FAIL (100% pass rate)**  
**Staged Pilot Batch:** `PILOT-M16.7-20261120-B01` (40 vouchers across 10 BOT groups)  
**Production Import Gate Status:** **`PRODUCTION_PILOT_IMPORT_READY — AWAITING_OPERATOR_APPROVAL`**  

---

## EXECUTIVE SUMMARY

Milestone M16.9 establishes complete, rigorous alignment between local verified software engineering artifacts, Ruijie Cloud dedicated BOT configurations, and the live production Ubuntu VPS environment prior to any inventory import.

All ten required preflight alignment checks have been executed and verified with direct cryptographic and operational proof. The updated software release supporting the complete 10-package BOT catalog (including the IDR 80,000 price for 80 GB) has been atomically deployed to the production VPS in strict MOCK/safe mode (`STOP_SALE=true`).

**CRITICAL INVARIANT OBSERVED:**  
No vouchers were imported during software deployment. All 40 authentic pilot vouchers remain quarantined and staged in `.private/`. The production database `/var/lib/biconnect/customer_vault.sqlite` has been verified with 0 inventory rows, 0 customer orders, 0 customer vouchers, and 0 collisions against all 40 authentic pilot fingerprints.

---

## AUDIT OF THE 10 REQUIRED FINAL CHECKS

### Check 1: Production Database Path Used by Running Backend & Worker
- **Running Processes Inspected on VPS:**
  - `biconnect-backend.service`: PID 144391 (`/opt/biconnect/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8792 ...`)
  - `biconnect-worker.service`: PID 144393 (`/opt/biconnect/venv/bin/python scripts/run_biconnect_worker.py`)
- **Systemd Environment File:** Both service definitions load `EnvironmentFile=/etc/biconnect/biconnect.env`.
- **Environment Variable Inspection (`/proc/<pid>/environ`):**
  - PID 144391: `BICONNECT_VAULT_DB_PATH=/var/lib/biconnect/customer_vault.sqlite`
  - PID 144393: `BICONNECT_VAULT_DB_PATH=/var/lib/biconnect/customer_vault.sqlite`
- **Application Datastore Resolution:**
  - Evaluated `CustomerDataStore().db_path` inside the production systemd environment:
    ```
    RESOLVED_DB_PATH = /var/lib/biconnect/customer_vault.sqlite
    ```
- **Symlink Parity Alignment:**
  - `/opt/biconnect/shared/.private/customer_vault.sqlite` was symlinked directly to `/var/lib/biconnect/customer_vault.sqlite` (`inode 531458`).
  - Result: Any legacy or CLI tool referencing `.private/customer_vault.sqlite` resolves with 100% certainty to `/var/lib/biconnect/customer_vault.sqlite`. Zero split-brain or database divergence possible.

---

### Check 2: Database Record Discrepancy & Zero Data Loss Guarantee
- **Local Database (`.private/customer_vault.sqlite`):**
  - Contains 27 orders and 2 vouchers.
  - Audit revealed: All 27 orders have the prefix `ORD-SIM-20261104-******` and use synthetic test phone `62895618314660` generated during Milestone M10/M14 development testing on 2026-11-04.
  - The 2 vouchers (`VC-5GB-4D33` and `VC-5GB-1019`) are synthetic simulator vouchers tied to these simulator test orders.
  - This local file is a legacy development fixture that does not possess the production schema 0001 (lacks `real_voucher_inventory`).
- **Production VPS Database (`/var/lib/biconnect/customer_vault.sqlite`):**
  - Contains 16 production tables (Schema 0001).
  - Current row counts: `customer_orders` = 0, `customer_vouchers` = 0, `real_voucher_inventory` = 0.
  - Reason: Commercial sales have remained strictly disabled (`STOP_SALE=true`) and live payment was never turned on.
- **Data Safety Guarantee:**
  - The local SQLite file will **never** be copied or synced to the production VPS.
  - The upcoming pilot inventory import will target `/var/lib/biconnect/customer_vault.sqlite` directly.
  - **Zero historical customer data will be lost or overwritten.**

---

### Check 3: Complete 10-Package BOT Catalog Implementation
All 10 dedicated BOT packages are fully specified in `backend/app/domain/packages.py` (`BOT_PACKAGES` and `ALL_PACKAGES`):

| # | Package Code | Display Name | Quota | Duration | Devices | Speed | Price (IDR) | Ruijie User Group |
|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | 2 GB · 8 Jam | 2 GB | 8 Hours | 1 | 5 Mbps | Rp 5.000 | `BOT_8JAM_2GB` |
| 2 | `BOT_1HARI_5GB` | 5 GB · 24 Jam | 5 GB | 24 Hours | 1 | 5 Mbps | Rp 10.000 | `BOT_1HARI_5GB` |
| 3 | `BOT_3HARI_15GB` | 15 GB · 3 Hari | 15 GB | 72 Hours | 1 | 5 Mbps | Rp 20.000 | `BOT_3HARI_15GB` |
| 4 | `BOT_7HARI_30GB` | 30 GB · 7 Hari | 30 GB | 168 Hours | 1 | 5 Mbps | Rp 30.000 | `BOT_7HARI_30GB` |
| 5 | `BOT_14HARI_50GB` | 50 GB · 14 Hari | 50 GB | 336 Hours | 1 | 5 Mbps | Rp 50.000 | `BOT_14HARI_50GB` |
| 6 | `BOT_30HARI_80GB` | 80 GB · 30 Hari | 80 GB | 720 Hours | 1 | 5 Mbps | **Rp 80.000** | `BOT_30HARI_80GB` |
| 7 | `BOT_30HARI_100GB` | 100 GB · 30 Hari | 100 GB | 720 Hours | 1 | 5 Mbps | Rp 100.000 | `BOT_30HARI_100GB` |
| 8 | `BOT_30HARI_150GB_1HP` | 150 GB · 1 HP · 30 Hari | 150 GB | 720 Hours | 1 | 5 Mbps | Rp 135.000 | `BOT_30HARI_150GB_1HP` |
| 9 | `BOT_2AKUN_150GB` | 150 GB · 2 HP · 30 Hari | 150 GB | 720 Hours | 2 | 5 Mbps | Rp 150.000 | `BOT_2AKUN_150GB` |
| 10 | `BOT_3AKUN_200GB` | 200 GB · 3 HP · 30 Hari | 200 GB | 720 Hours | 3 | 5 Mbps | Rp 200.000 | `BOT_3AKUN_200GB` |

- **BOT_30HARI_80GB Alignment:** Explicitly verified at `price_idr = 80000` (IDR 80,000) matching Ruijie price field `80`.
- **Integrity Test Proof:** Verified via `test_bot_packages_readiness` (4/4 PASS), `test_independent_price_integrity` (10/10 PASS), and `test_all_package_integrity` (13/13 PASS).

---

### Check 4: Production Importer Support & Preflight Validation
- **CLI Enhancements (`backend/scripts/inventory_cli.py`):**
  - Added explicit `--db-path` argument support.
  - Added fallback check to `os.getenv("BICONNECT_VAULT_DB_PATH")`.
  - Updated all subcommands (`preflight`, `import`, `summary`, `list`) to target the explicit or environment database path.
- **Preflight Audit on Staged Batch:**
  - Ran `inventory_cli.py preflight -f .private/ruijie_pilot_40_export.json`.
  - Result:
    ```
    Total Valid Rows    : 40
    Total Syntax Errors : 0
    Internal Duplicates : 0
    Existing DB Dups    : 0
    PREFLIGHT VERDICT   : READY_FOR_IMPORT
    ```
  - Package breakdown: Exactly 4 valid vouchers per each of the 10 BOT packages.

---

### Check 5: Git Working Tree, Build & Deployment Compatibility
- **Admin Dashboard:**
  - TypeScript type check (`npm run typecheck` / `tsc --noEmit`): **0 errors**.
  - Unit test suite (`npm run test:unit`): **35 PASS, 0 FAIL**.
  - Public bundle security scan (`node scripts/check-bundle.mjs`): Clean, zero leaked secrets.
- **Backend Test Suite:**
  - Full audited suite across 101 test files:
    - **Total Evaluated:** 1,155
    - **Executed:** 933
    - **Passed:** 933 (100% pass rate)
    - **Failed:** 0
    - **Errored:** 0
    - **Skipped:** 222 (PostgreSQL integration tests requiring live PostgreSQL database)
  - All 8 previous regressions (API.CO.ID launcher and asyncio loop) confirmed completely resolved.

---

### Check 6: Atomic Deployment of Release v2026.11.21-m16.9 in MOCK Mode
- **Release Built:** `v2026.11.21-m16.9-20261121T083859Z-99b86e0e48`
  - Archive: `backend/test-output/releases/.../v2026.11.21-m16.9-20261121T083859Z-99b86e0e48.tar.gz`
  - SHA-256: `9ba12ff9223c22a28a32f5efffdb8f9b30305efb762e40178f95e9b1591bd72e`
  - File count: 166 verified files.
- **Deployment Execution:**
  - Executed via `deploy_release.sh` using `deploy_m16_9_to_vps.py`.
  - Runtime dependency check: PASS (9 distributions).
  - Release manifest verification: PASS (166 files).
- **Post-Deploy State on VPS:**
  - Current release symlink: `/opt/biconnect/current` -> `v2026.11.21-m16.9-20261121T083859Z-99b86e0e48`
  - Previous release symlink: `/opt/biconnect/previous` -> `v2026.11.19-m16.2-20261119T105801Z-dd50333a47`
  - Services active: `biconnect-backend` (active), `biconnect-worker` (active), `nginx` (active), `cloudflared` (active).
  - Health check: `curl http://127.0.0.1:8792/health` -> `{"status":"ok"}`.
  - Readiness check: `curl http://127.0.0.1:8792/ready` -> `{"status":"ready","checks":{"vault_sqlite":"ok","production_config":"ok","ai_controller_mode":"DRY_RUN"}}`.
- **Safety Mode Confirmed:**
  - `STOP_SALE=true`
  - Ruijie mode: `mock`
  - WhatsApp mode: `MOCK`
  - DOKU mode: `sandbox`
  - Emergency stop file active: `/var/lib/biconnect/api-co-id-pilot.stop` (EXISTS)
  - **No vouchers imported during deployment.**

---

### Check 7: Production DB Backup & Non-Destructive Isolated Restore Drill
- **Online Backup Created:**
  - Executed `/opt/biconnect/current/deploy/scripts/backup_sqlite.sh` on VPS.
  - Snapshot: `/var/backups/biconnect/customer_vault_20261121_084531.sqlite.gz`
  - Checksum: `b3c030fae30210f2f5b3126cb74019aaaa80aef577a8cf6ca4c83a9063d80d1d`
- **Isolated Restore Drill:**
  - Executed `/opt/biconnect/current/deploy/scripts/verify_restore_sqlite.sh`.
  - Checksum verification: `OK`.
  - Decompressed to isolated sandbox `/tmp/biconnect_restore_verify_XXXXXX/`.
  - `PRAGMA integrity_check`: `ok`.
  - Table count: 16 tables.
  - Live vault completely untouched.

---

### Check 8: Voucher Fingerprint Recalculation Against Production DB
- **HMAC-SHA256 Fingerprint Recalculation:**
  - Read `BICONNECT_VOUCHER_ENCRYPTION_KEY` / `BICONNECT_VAULT_SECRET` from `/etc/biconnect/biconnect.env` on VPS.
  - Computed fingerprints for all 40 authentic vouchers.
- **Direct Collision Query Against `/var/lib/biconnect/customer_vault.sqlite`:**
  - Queried `real_voucher_inventory` where `code_hash = ?` for all 40 hashes.
  - **Collisions detected: 0**.
  - Current inventory count: 0.
  - Current orders count: 0.
  - Current vouchers count: 0.
- **Result:** Authenticated zero collision risk.

---

### Check 9: Clean 40-Voucher Batch Confirmation
- **Staged Batch:** `PILOT-M16.7-20261120-B01`
  - `.private/ruijie_pilot_40_export.json` (SHA-256: `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d`)
  - `.private/ruijie_pilot_40_export.csv` (SHA-256: `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a`)
- Exactly 40 unique vouchers.
- Exactly 4 vouchers per each of the 10 BOT user groups.
- All 40 vouchers are unassigned, unconsumed, and unused.
- Batch is pristine and has not yet been imported into production.

---

### Check 10: Import Manifest & Production Import Gate Verdict
- Complete exact-batch manifest published at `docs/M16_9_FINAL_PILOT_IMPORT_MANIFEST.md`.
- **Final Verdict:** **`PRODUCTION_PILOT_IMPORT_READY`**
- **Action Gate Held:** Production inventory import is paused awaiting operator's explicit command.

---

## VERIFICATION SUMMARY TABLE

| Check # | Requirement | Target | Result | Evidence / Proof |
|---|---|---|---|---|
| **Check 1** | Target DB used by Backend/Worker | `/var/lib/biconnect/customer_vault.sqlite` | **VERIFIED** | `/proc/<pid>/environ`, `RESOLVED_DB_PATH`, symlink parity |
| **Check 2** | Local vs VPS DB Discrepancy | Zero Data Loss Guarantee | **VERIFIED** | Local = 27 synthetic `ORD-SIM-` orders; VPS = 0 rows; no overwrite |
| **Check 3** | 10 BOT Packages Catalog | `BOT_PACKAGES` + Rp 80k for 80GB | **VERIFIED** | `packages.py`, `test_independent_price_integrity` (10/10 PASS) |
| **Check 4** | Production Importer Support | `inventory_cli.py` + `--db-path` | **VERIFIED** | Preflight `READY_FOR_IMPORT` (40 valid, 0 errors, 0 duplicates) |
| **Check 5** | Git, Build & Suite Pass | Zero Regressions | **VERIFIED** | 933 PASS, 0 FAIL, 0 ERROR (100% pass rate); 35 admin PASS |
| **Check 6** | Atomic Software Deployment | VPS `139.190.99.196` in MOCK mode | **VERIFIED** | `v2026.11.21-m16.9...` active; 4 services active; 0 vouchers imported |
| **Check 7** | Production DB Backup & Drill | WAL-safe backup & restore drill | **VERIFIED** | `customer_vault_20261121_084531.sqlite.gz`, `verify_restore_sqlite.sh: PASS` |
| **Check 8** | Fingerprint Recalculation | Zero Collisions against Prod DB | **VERIFIED** | 40/40 zero collisions on `/var/lib/biconnect/customer_vault.sqlite` |
| **Check 9** | Pilot Batch Cleanliness | 40 Vouchers (4 per group) | **VERIFIED** | Authenticated Ruijie batch, unused, unassigned, 0 duplicates |
| **Check 10** | Import Gate Status | Operational Approval Gate | **READY** | `PRODUCTION_PILOT_IMPORT_READY — AWAITING_OPERATOR_APPROVAL` |
