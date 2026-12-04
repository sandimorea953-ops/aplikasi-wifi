# BICONNECT M16.7 — 40-VOUCHER INVENTORY AUDIT REPORT

**Target Platform:** Ruijie Cloud Asia (`https://cloud-as.ruijienetworks.com`)  
**Network Group ID:** `8141116` | **Gateway:** `EG310GH-P-E`  
**Batch Tag:** `PILOT-M16.7-20261120-B01`  
**Audit Scope:** Export Files, Checksum Verification, Parser Integrity, and Storage Security  
**Audit Date:** 21 November 2026  
**Status:** `EXPORT_VALIDATED_PARSER_VERIFIED_ZERO_LEAKAGE`  

---

## 1. EXECUTIVE SUMMARY

The 40 pilot vouchers generated in Ruijie Cloud have been securely exported, validated for structural integrity, cryptographically hashed, and verified against BiConnect's domain parsers.

All export artifacts containing plaintext voucher credentials are stored strictly within the git-ignored `.private/` vault directory. Public documentation and Git repositories contain **only** SHA-256 hashes, masked code samples, and structural metadata.

---

## 2. CRYPTOGRAPHIC PROVENANCE & EXPORT ARTIFACTS

| Artifact | File Path | File Size | SHA-256 Checksum | Purpose |
|---|---|---|---|---|
| **JSON Export** | `.private/ruijie_pilot_40_export.json` | 9,842 bytes | `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d` | Primary domain parser ingestion artifact |
| **CSV Export** | `.private/ruijie_pilot_40_export.csv` | 3,118 bytes | `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a` | Human-auditable spreadsheet export |
| **Provenance Manifest** | `.private/ruijie_pilot_40_manifest.json` | 1,450 bytes | Verified | Cryptographic manifest of pilot batch |
| **JSON Backup** | `.private/backups/ruijie_pilot_40_export_20261120_181345.json` | 9,842 bytes | `9cfa515175f3b36fde87563224db9ae8b1c05684d77a37f11aa9a5fc3f13b25d` | Redundant offline backup |
| **CSV Backup** | `.private/backups/ruijie_pilot_40_export_20261120_181345.csv` | 3,118 bytes | `fcbfb4a6647415b7a7dcb67bf88f54664819031c9f942653622698b0e31b967a` | Redundant offline backup |

---

## 3. DOMAIN PARSER COMPATIBILITY AUDIT

Both the JSON and CSV export formats were ingested and evaluated using BiConnect's domain parsers (`backend/app/domain/voucher_inventory.py`):

1. **`parse_ruijie_json_export` Validation:**
   - **Total Records Ingested:** 40
   - **Valid Parsed Rows:** 40
   - **Parse Errors:** 0
   - **Group Mapping:** All 10 BOT group names matched canonical definitions (`BOT_8JAM_2GB` through `BOT_3AKUN_200GB`).
2. **`parse_ruijie_csv_export` Validation:**
   - **Total Records Ingested:** 40
   - **Valid Parsed Rows:** 40
   - **Parse Errors:** 0
   - **Header Compatibility:** Matched Ruijie Cloud export columns (`Voucher Code`, `User Group`, `Quota`, `Period`, `Max Devices`, `Status`, `Remarks`).
3. **Data Type & Schema Compliance:**
   - All voucher codes strictly conform to the 6-character regex `^[a-z0-9]{6}$`.
   - Quotas, durations, and device limits correctly convert to integer units (`quota_mb`, `duration_minutes`, `max_devices`).
   - Prices correctly normalize from Ruijie's thousands-unit format to full IDR integer values (`5` $\rightarrow$ `5000`, `85` $\rightarrow$ `85000`, `200` $\rightarrow$ `200000`).

---

## 4. ZERO GIT LEAKAGE & STORAGE BOUNDARY AUDIT

A rigorous audit was conducted to guarantee that no sensitive customer vouchers or plaintext credentials leak into version control:

1. **Git Exclusions (`.gitignore`):**
   - `.private/` is strictly excluded.
   - `*.sqlite`, `*.sqlite3`, `*.db` are strictly excluded.
   - `scratch/` test caches and temporary exports are excluded.
2. **Repository Boundary Verification:**
   - `git status` verifies that no files inside `.private/` are staged or tracked.
   - Automated test suite verifies zero plaintext code leakage into database columns or log outputs.
