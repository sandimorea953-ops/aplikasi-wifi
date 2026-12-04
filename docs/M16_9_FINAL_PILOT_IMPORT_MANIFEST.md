# BICONNECT M16.9 — FINAL PILOT INVENTORY IMPORT MANIFEST

**Document Version:** 1.0.0  
**Timestamp:** 2026-11-21T08:46:00Z  
**Batch Identifier:** `PILOT-M16.7-20261120-B01`  
**Current Status:** `PRODUCTION_PILOT_IMPORT_READY — AWAITING_OPERATOR_APPROVAL`  
**Target Host:** Ubuntu 24.04 Production VPS (`139.190.99.196`)  
**Target Database:** `/var/lib/biconnect/customer_vault.sqlite`  
**Active Software Release:** `v2026.11.21-m16.9-20261121T083859Z-99b86e0e48`  
**Pre-Import Backup Archive:** `/var/backups/biconnect/customer_vault_20261121_084531.sqlite.gz`  
**Pre-Import Backup Checksum:** `b3c030fae30210f2f5b3126cb74019aaaa80aef577a8cf6ca4c83a9063d80d1d`  

---

## 1. AUTHENTIC STAGED BATCH PROVENANCE & ARTIFACTS

All vouchers in this batch were created on Ruijie Cloud under Network Group ID `8141116` during Milestone M16.7, exported directly, and quarantined locally in `.private/`.

| File Path | Format | Size | SHA-256 Checksum |
|---|---|---|---|
| `.private/ruijie_pilot_40_export.json` | JSON | 13,858 bytes | `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d` |
| `.private/ruijie_pilot_40_export.csv` | CSV | 2,829 bytes | `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a` |
| `.private/ruijie_pilot_40_manifest.json` | JSON Manifest | 3,365 bytes | `939ae78dfaf8b21e429ffb841e3d1e70480c4062a859111136824de05b35cc28` |

---

## 2. PACKAGE ALLOCATION & INVENTORY SPECIFICATION

The batch contains exactly **40 vouchers** distributed equally (4 vouchers per package) across all 10 dedicated BOT packages:

| # | Package Code | Ruijie User Group | Quota (GB) | Duration | Devices | Speed | Price (IDR) | Batch Count |
|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | 2 GB | 8 Hours | 1 | 5 Mbps | Rp 5.000 | 4 |
| 2 | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | 5 GB | 24 Hours | 1 | 5 Mbps | Rp 10.000 | 4 |
| 3 | `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | 15 GB | 72 Hours | 1 | 5 Mbps | Rp 20.000 | 4 |
| 4 | `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | 30 GB | 168 Hours | 1 | 5 Mbps | Rp 30.000 | 4 |
| 5 | `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | 50 GB | 336 Hours | 1 | 5 Mbps | Rp 50.000 | 4 |
| 6 | `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | 80 GB | 720 Hours | 1 | 5 Mbps | Rp 80.000 | 4 |
| 7 | `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | 100 GB | 720 Hours | 1 | 5 Mbps | Rp 100.000 | 4 |
| 8 | `BOT_30HARI_150GB_1HP` | `BOT_30HARI_150GB_1HP` | 150 GB | 720 Hours | 1 | 5 Mbps | Rp 135.000 | 4 |
| 9 | `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | 150 GB | 720 Hours | 2 | 5 Mbps | Rp 150.000 | 4 |
| 10 | `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | 200 GB | 720 Hours | 3 | 5 Mbps | Rp 200.000 | 4 |
| **TOTAL** | — | — | — | — | — | — | — | **40** |

---

## 3. PRE-IMPORT VERIFICATION STATUS

1. **Target Database Audit:**
   - Database: `/var/lib/biconnect/customer_vault.sqlite` on VPS `139.190.99.196`
   - `PRAGMA integrity_check`: `ok`
   - Table count: 16 tables (Schema 0001)
   - Current Inventory Count: **0 rows**
   - Current Customer Orders: **0 rows**
   - Current Customer Vouchers: **0 rows**
2. **Fingerprint Collision Recalculation:**
   - Recalculated HMAC-SHA256 fingerprints across all 40 authentic vouchers using production encryption key.
   - Database collision query: **0 collisions detected**.
3. **Restoration Drill Verification:**
   - Online backup verified: `customer_vault_20261121_084531.sqlite.gz`
   - Non-destructive decompression & verification: `verify_restore_sqlite.sh` PASSED.
4. **Safety Boundaries Enforced:**
   - `STOP_SALE=true`
   - `BICONNECT_RUIJIE_MODE=mock`
   - `BICONNECT_API_CO_ID_MODE=MOCK`
   - `BICONNECT_DOKU_MODE=sandbox`
   - Emergency stop active: `/var/lib/biconnect/api-co-id-pilot.stop`

---

## 4. EXECUTION PLAN UPON OPERATOR AUTHORIZATION

When the operator authorizes production import, the following single, audited import procedure will be executed:

1. **Pre-Import Lock & Backup:**
   Execute fresh WAL-safe backup of `/var/lib/biconnect/customer_vault.sqlite`.
2. **Transfer Export File to Secure Staging:**
   SCP `.private/ruijie_pilot_40_export.json` to `/tmp/ruijie_pilot_40_export.json` (mode `0600`).
3. **Execute Importer:**
   Run `/opt/biconnect/venv/bin/python /opt/biconnect/current/backend/scripts/inventory_cli.py --db-path /var/lib/biconnect/customer_vault.sqlite import -f /tmp/ruijie_pilot_40_export.json -o OP-ADMIN-M16.9`.
4. **Verify Post-Import Invariants:**
   - Expected Imported: exactly 40 vouchers.
   - Expected Duplicates: 0.
   - Expected Invalid: 0.
   - Available stock per BOT package: exactly 4 vouchers.
   - Verify zero plaintext credentials in logs or console output.
5. **Secure Cleanup:**
   Immediately securely remove staging export file (`shred -u /tmp/ruijie_pilot_40_export.json` or `rm -f`).

---

## 5. GATE STATUS & HOLD DECLARATION

```
================================================================================
   PRODUCTION IMPORT GATE STATUS: READY (HOLDING FOR OPERATOR APPROVAL)
================================================================================
[x] Software Release v2026.11.21-m16.9 Atomically Deployed to VPS
[x] 10 BOT Packages Catalog Verified (Rp 80.000 for 80 GB)
[x] Production DB Inode & Symlink Parity Verified (/var/lib/biconnect/customer_vault.sqlite)
[x] Local 27 orders / 2 vouchers confirmed as synthetic development artifacts
[x] VPS Database verified pristine (0 inventory, 0 orders, 0 vouchers)
[x] Zero Fingerprint Collisions across all 40 Authentic Pilot Codes
[x] Backup & Isolated Restore Drill Verified (verify_restore_sqlite.sh: PASS)
[x] Audited Suite: 933 PASS, 0 FAIL, 0 ERROR (100% pass rate)
[!] NO VOUCHERS HAVE BEEN IMPORTED INTO PRODUCTION
[!] ALL 40 PILOT VOUCHERS REMAIN QUARANTINED AND STAGED
================================================================================
```
