# BICONNECT M16.7 — PRODUCTION IMPORT APPROVAL MANIFEST

**Batch Identifier:** `PILOT-M16.7-20261120-B01`  
**Network Group ID:** `8141116` | **Gateway:** `EG310GH-P-E`  
**Creation Platform:** Ruijie Cloud Asia (`https://cloud-as.ruijienetworks.com`)  
**Prepared Date:** 21 November 2026  
**Status:** `STAGED_READY_FOR_OPERATOR_APPROVAL`  

> [!WARNING]
> This manifest is a **staged deployment specification**. Production inventory mutation is strictly gated and requires **explicit operator authorization**. Do not execute automatic ingestion into production databases without separate approval.

---

## 1. CRYPTOGRAPHIC PROVENANCE & SOURCE FILES

| Field | Detail |
|---|---|
| **Batch Identifier** | `PILOT-M16.7-20261120-B01` |
| **Source JSON Export** | `.private/ruijie_pilot_40_export.json` |
| **JSON SHA-256 Checksum** | `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d` |
| **Source CSV Export** | `.private/ruijie_pilot_40_export.csv` |
| **CSV SHA-256 Checksum** | `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a` |
| **Provenance Manifest** | `.private/ruijie_pilot_40_manifest.json` |
| **Exact Record Count** | **40 vouchers** |
| **Voucher Status in Cloud** | 100% `Tidak digunakan` (Unused) |
| **Rate Limit** | `5 Mbps Up / 5 Mbps Down` |

---

## 2. TEN-GROUP DISTRIBUTION & ELIGIBILITY AUDIT

| # | Package / Group Code | Quota | Duration | Max Dev | Price | Qty | Existing Collisions | Eligibility Count | Masked Samples |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | 2 GB | 8 Hours | 1 | Rp 5.000 | 4 | **0** | **4 (100%)** | `RJ-***-3cpt`, `RJ-***-saya` |
| 2 | `BOT_1HARI_5GB` | 5 GB | 24 Hours | 1 | Rp 10.000 | 4 | **0** | **4 (100%)** | `RJ-***-urfd`, `RJ-***-uduu` |
| 3 | `BOT_3HARI_15GB` | 15 GB | 3 Days | 1 | Rp 20.000 | 4 | **0** | **4 (100%)** | `RJ-***-uay6`, `RJ-***-pkmy` |
| 4 | `BOT_7HARI_30GB` | 30 GB | 7 Days | 1 | Rp 30.000 | 4 | **0** | **4 (100%)** | `RJ-***-pkae`, `RJ-***-xjq3` |
| 5 | `BOT_14HARI_50GB` | 50 GB | 14 Days | 1 | Rp 50.000 | 4 | **0** | **4 (100%)** | `RJ-***-rceb`, `RJ-***-vffd` |
| 6 | `BOT_30HARI_80GB` | 80 GB | 30 Days | 1 | Rp 85.000 | 4 | **0** | **4 (100%)** | `RJ-***-fvw5`, `RJ-***-vnpx` |
| 7 | `BOT_30HARI_100GB` | 100 GB | 30 Days | 1 | Rp 100.000 | 4 | **0** | **4 (100%)** | `RJ-***-83js`, `RJ-***-in65` |
| 8 | `BOT_30HARI_150GB_1HP`| 150 GB | 30 Days | 1 | Rp 135.000 | 4 | **0** | **4 (100%)** | `RJ-***-jgnb`, `RJ-***-b6g6` |
| 9 | `BOT_2AKUN_150GB` | 150 GB | 30 Days | 2 | Rp 150.000 | 4 | **0** | **4 (100%)** | `RJ-***-runp`, `RJ-***-gvhv` |
| 10| `BOT_3AKUN_200GB` | 200 GB | 30 Days | 3 | Rp 200.000 | 4 | **0** | **4 (100%)** | `RJ-***-iqz7`, `RJ-***-ext5` |
| **TOTAL** | **10 Groups** | — | — | — | — | **40** | **0** | **40 Eligible** | **100% PASS** |

- **Existing-Stock Collision Count:** Exactly **`0`** collisions against local `.private/customer_vault.sqlite`.
- **Verified Eligibility Count:** Exactly **`40`** records verified schema-valid and eligible for import.

---

## 3. MANDATORY PRE-IMPORT BACKUP PROCEDURE

Before executing any production import, the following automated online backup must be executed:

```bash
# 1. Local backup
cp .private/customer_vault.sqlite .private/backups/customer_vault.pre_m16_7_pilot_import.sqlite.bak

# 2. Production VPS backup (if importing on VPS)
sudo sqlite3 /var/lib/biconnect/customer_vault.sqlite \
  ".backup '/var/backups/biconnect/customer_vault.pre_m16_7_pilot_import.sqlite'"
sudo cp /etc/biconnect/biconnect.env /var/backups/biconnect/config/biconnect.env.pre_m16_7_pilot.bak
```

---

## 4. CONTROLLED INGESTION PROCEDURE (ONCE APPROVED)

Upon receiving explicit operator approval, the import is executed via BiConnect's hardened domain store method:

```python
from app.domain.customer_store import CustomerDataStore
from app.domain.voucher_inventory import parse_ruijie_json_export

# Target production vault
store = CustomerDataStore(db_path=".private/customer_vault.sqlite")

with open(".private/ruijie_pilot_40_export.json", "r", encoding="utf-8") as f:
    parsed_rows, parse_errors = parse_ruijie_json_export(f.read())

assert len(parse_errors) == 0, f"Parse errors: {parse_errors}"

result = store.import_inventory_batch(
    parsed_rows,
    batch_id="PILOT-M16.7-20261120-B01",
    operator_id="OP-WAHYU"
)
assert result.imported_count == 40
assert result.duplicate_count == 0
assert result.invalid_count == 0
```

---

## 5. POST-IMPORT INTEGRITY VERIFICATION

Immediately following batch ingestion, the following SQL assertions must be validated:

```sql
-- 1. Total imported count check
SELECT count(*) FROM real_voucher_inventory 
WHERE source_batch_id='PILOT-M16.7-20261120-B01';
-- EXPECTED: 40

-- 2. Status distribution check
SELECT status, count(*) FROM real_voucher_inventory 
WHERE source_batch_id='PILOT-M16.7-20261120-B01' 
GROUP BY status;
-- EXPECTED: AVAILABLE = 40

-- 3. Ten-package parity check
SELECT package_code, count(*) FROM real_voucher_inventory 
WHERE source_batch_id='PILOT-M16.7-20261120-B01' 
GROUP BY package_code;
-- EXPECTED: Exactly 4 per each of the 10 package codes

-- 4. Audit ledger verification
SELECT count(*) FROM inventory_audit_ledger 
WHERE reason='BATCH_IMPORT' AND after_status='AVAILABLE';
-- EXPECTED: >= 40
```

---

## 6. ROLLBACK & REVOCATION RUNBOOK

If any anomaly occurs post-import, the staged batch can be revoked cleanly without impacting legacy customer data:

### 6.1 Selective SQL Purge (Immediate)
```sql
-- Purge available unallocated pilot vouchers
DELETE FROM real_voucher_inventory 
WHERE source_batch_id='PILOT-M16.7-20261120-B01' 
  AND status='AVAILABLE';
```

### 6.2 Full Database Restoration (Disaster Recovery)
```bash
# Local restore
cp .private/backups/customer_vault.pre_m16_7_pilot_import.sqlite.bak .private/customer_vault.sqlite

# VPS restore
sudo cp /var/backups/biconnect/customer_vault.pre_m16_7_pilot_import.sqlite /var/lib/biconnect/customer_vault.sqlite
sudo systemctl restart biconnect-backend biconnect-worker
```

### 6.3 Cloud Batch Invalidation (Ruijie Console)
Navigate to `Autentikasi & Akun` $\rightarrow$ `Voucher`, filter by `Nama Depan = PILOT-M16.7-20261120-*-B01`, select all 40 records, and click `Hapus`. Completed in under 60 seconds.
