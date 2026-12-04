# BICONNECT M16.8 — SAFE PRODUCTION INVENTORY IMPORT PLAN

**Milestone:** M16.8 — Regression Recovery & Production Inventory Import Gate  
**Execution Condition:** **HELD AT GATE — REQUIRES EXPLICIT OPERATOR APPROVAL**  
**Staged Batch Identifier:** `PILOT-M16.7-20261120-B01`  
**Total Vouchers to Ingest:** Exactly 40 Authentic Ruijie Cloud Vouchers  
**Date:** 21 November 2026  

---

## 1. STAGED PILOT INVENTORY PROVENANCE & INTEGRITY

The 40 pilot vouchers were created directly on Ruijie Cloud Asia in Network Group `8141116` by operator `WAHYU`. All credentials remain unconsumed (`0 MB`), active, and strictly staged in `.private/`:

| File | Path | Cryptographic SHA-256 Hash |
|---|---|---|
| **JSON Export** | `.private/ruijie_pilot_40_export.json` | `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d` |
| **CSV Export** | `.private/ruijie_pilot_40_export.csv` | `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a` |
| **Manifest** | `.private/ruijie_pilot_40_manifest.json` | `939ae78dfaf8b21e429ffb841e3d1e70480c4062a859111136824de05b35cc28` |

### Ten Package Ingestion Matrix

| # | Package Code | Target Quota | Duration | Max Devices | Speed | Price | Qty |
|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | 2 GB (2,048 MB) | 8 Hours | 1 | 5M/5M | Rp 5.000 | 4 |
| 2 | `BOT_1HARI_5GB` | 5 GB (5,120 MB) | 24 Hours | 1 | 5M/5M | Rp 10.000 | 4 |
| 3 | `BOT_3HARI_15GB` | 15 GB (15,360 MB) | 3 Days | 1 | 5M/5M | Rp 20.000 | 4 |
| 4 | `BOT_7HARI_30GB` | 30 GB (30,720 MB) | 7 Days | 1 | 5M/5M | Rp 30.000 | 4 |
| 5 | `BOT_14HARI_50GB` | 50 GB (51,200 MB) | 14 Days | 1 | 5M/5M | Rp 50.000 | 4 |
| 6 | `BOT_30HARI_80GB` | 80 GB (81,920 MB) | 30 Days | 1 | 5M/5M | Rp 85.000* | 4 |
| 7 | `BOT_30HARI_100GB` | 100 GB (102,400 MB) | 30 Days | 1 | 5M/5M | Rp 100.000 | 4 |
| 8 | `BOT_30HARI_150GB_1HP` | 150 GB (153,600 MB) | 30 Days | 1 | 5M/5M | Rp 135.000 | 4 |
| 9 | `BOT_2AKUN_150GB` | 150 GB (153,600 MB) | 30 Days | 2 (Shared) | 5M/5M | Rp 150.000 | 4 |
| 10 | `BOT_3AKUN_200GB` | 200 GB (204,800 MB) | 30 Days | 3 (Shared) | 5M/5M | Rp 200.000 | 4 |
| **TOTAL** | **10 Packages** | — | — | — | — | — | **40** |

*\*Note: Ruijie user group rate field configured as 80; public checkout rate aligned at Rp 85.000.*

---

## 2. STEP-BY-STEP SAFE IMPORT PROCEDURE

When explicit operator approval is granted, the import must follow this atomic 5-step sequence:

### Step 1: Pre-Import Snapshot & Integrity Check
```bash
# 1. Create timestamped physical backup of production database
cp .private/customer_vault.sqlite .private/backups/customer_vault_pre_pilot_import_$(date +%Y%m%d_%H%M%S).sqlite

# 2. Verify database page integrity
sqlite3 .private/customer_vault.sqlite "PRAGMA integrity_check;"
# Output must be: ok
```

### Step 2: Cryptographic Hash Verification
```bash
# Verify export file has not been altered since staging
sha256sum .private/ruijie_pilot_40_export.json
# Expected: 9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d
```

### Step 3: Automated Preflight Dry-Run
```powershell
& "backend\.venv\Scripts\python.exe" backend\scripts\inventory_cli.py --environment production preflight --file .private\ruijie_pilot_40_export.json
```
**Gate Requirement:** Must output `PREFLIGHT VERDICT: READY_FOR_IMPORT`, 0 internal duplicates, and 0 database duplicates.

### Step 4: Atomic Encrypted Import Execution
```powershell
& "backend\.venv\Scripts\python.exe" backend\scripts\inventory_cli.py --environment production import --file .private\ruijie_pilot_40_export.json --operator-id "OP-WAHYU"
```
**Execution Guarantees:**
- Wrapped in an immediate SQLite transaction (`BEGIN IMMEDIATE`).
- Each voucher code encrypted via AES-256-GCM (NIST SP 800-38D).
- Unique HMAC-SHA256 fingerprint (`code_hash`) generated for constant-time deduplication.
- Audit ledger entry created in `inventory_audit_ledger` with batch metadata.
- If any single record fails or triggers a collision, the entire transaction rolls back (`ROLLBACK`); zero partial records are saved.

### Step 5: Post-Import Verification & Inventory Reconciliation
```powershell
# 1. Verify inventory summary breakdown
& "backend\.venv\Scripts\python.exe" backend\scripts\inventory_cli.py --environment production summary

# 2. Verify masked inventory list (Zero plaintext leakage)
& "backend\.venv\Scripts\python.exe" backend\scripts\inventory_cli.py --environment production list --limit 50
```
Expected output: Exactly 4 AVAILABLE vouchers per each of the 10 packages (Total 40 AVAILABLE).

---

## 3. ROLLBACK & DISASTER RECOVERY RUNBOOK

If any failure occurs during or immediately following import:

### Scenario A: Preflight or Ingestion Failure
- The CLI tool automatically aborts and issues a `ROLLBACK`.
- The database remains in its pre-execution state.
- Inspect CLI error output for specific unparseable fields or unexpected database state.

### Scenario B: Post-Ingestion Anomaly Detected
If unexpected behavior occurs post-commit before public activation:
```bash
# 1. Stop background worker / API processes
systemctl stop biconnect-api biconnect-worker

# 2. Restore pre-import snapshot
cp .private/backups/customer_vault_pre_pilot_import_<timestamp>.sqlite .private/customer_vault.sqlite

# 3. Verify integrity
sqlite3 .private/customer_vault.sqlite "PRAGMA integrity_check;"

# 4. Restart services with STOP_SALE=true
systemctl start biconnect-api biconnect-worker
```

---

## 4. GATE STATUS DECLARATION

- **Current Status:** `M16_8_SAFE_IMPORT_PLAN_VERIFIED — GATE_LOCKED`
- **Operator Authorization Required:** Yes.
- **Production Safety Enforced:** `STOP_SALE=true`, Ruijie `MOCK`, WhatsApp `MOCK`, DOKU `sandbox`.
