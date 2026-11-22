# BICONNECT M19.4 — CATALOG INTEGRITY & INVARIANT CORRECTION

**Status:** APPROVED & RECONCILED  
**Milestone:** M19.4  
**Date:** 2026-11-22  
**Workstream:** WS30 (Catalog & Inventory Integrity Recovery)  
**Security Clearance:** Production Read-Only  

---

## 1. Executive Summary & Forensic Audit of M19.3 Discrepancy

During Milestone M19.3, a critical reporting discrepancy occurred:
- While `backend/app/domain/packages.py` in the code repository contained the approved 10 BOT packages, the documentation artifact `docs/M19_3_BOT_PROFILE_MAPPING.md` presented an erroneous matrix featuring unauthorized package codes (`BOT_3HARI_10GB`, `BOT_7HARI_20GB`, `BOT_15HARI_40GB`, `BOT_30HARI_50GB`, `BOT_30HARI_100GB_2HP`), synthetic group IDs (`888514`, `775510`, `668984`, etc.), and placeholder authProfileIds (`p_888514`).

Milestone **M19.4** formally invalidates those erroneous documentation artifacts and re-establishes the **strict operator-approved catalog invariant** across all software layers, schemas, tests, and documentation.

---

## 2. The Strict Operator-Approved Current BOT Catalog

Every approved BOT package provides **5 Mbps upload/download rate limit** and is strictly priced as follows:

| # | Package Code | Quota (GB / MB) | Duration (Days / Mins) | Device Limit | Rate Limits (Down / Up) | Approved Retail Price (IDR) | Ruijie Group Price Field |
| :-: | :--- | :--- | :--- | :-: | :-: | :-: | :-: |
| **1** | `BOT_8JAM_2GB` | 2 GB / 2,048 MB | 8 hours / 480 m | 1 HP | 5,120 / 5,120 kbps | **Rp5,000** | `5.0` |
| **2** | `BOT_1HARI_5GB` | 5 GB / 5,120 MB | 1 day / 1,440 m | 1 HP | 5,120 / 5,120 kbps | **Rp10,000** | `10.0` |
| **3** | `BOT_3HARI_15GB` | 15 GB / 15,360 MB | 3 days / 4,320 m | 1 HP | 5,120 / 5,120 kbps | **Rp20,000** | `20.0` |
| **4** | `BOT_7HARI_30GB` | 30 GB / 30,720 MB | 7 days / 10,080 m | 1 HP | 5,120 / 5,120 kbps | **Rp30,000** | `30.0` |
| **5** | `BOT_14HARI_50GB` | 50 GB / 51,200 MB | 14 days / 20,160 m | 1 HP | 5,120 / 5,120 kbps | **Rp50,000** | `50.0` |
| **6** | `BOT_30HARI_80GB` | 80 GB / 81,920 MB | 30 days / 43,200 m | 1 HP | 5,120 / 5,120 kbps | **Rp80,000** | `80.0` |
| **7** | `BOT_30HARI_100GB` | 100 GB / 102,400 MB | 30 days / 43,200 m | 1 HP | 5,120 / 5,120 kbps | **Rp100,000** | `100.0` |
| **8** | `BOT_30HARI_150GB_1HP` | 150 GB / 153,600 MB | 30 days / 43,200 m | 1 HP | 5,120 / 5,120 kbps | **Rp135,000** | `135.0` |
| **9** | `BOT_2AKUN_150GB` | 150 GB / 153,600 MB | 30 days / 43,200 m | 2 HP (Shared) | 5,120 / 5,120 kbps | **Rp150,000** | `150.0` |
| **10** | `BOT_3AKUN_200GB` | 200 GB / 204,800 MB | 30 days / 43,200 m | 3 HP (Shared) | 5,120 / 5,120 kbps | **Rp200,000** | `200.0` |

---

## 3. Legacy Catalog Preservation

The 8 legacy packages (`30HARI_80GB`, `14HARI_50GB`, `7HARI_25GB`, `3HARI_12GB`, `1HARI_5GB`, `8JAM_2GB`, `30HARI_140GB_2HP`, `30HARI_190GB_3HP`) remain preserved in `PACKAGES` to guarantee:
1. Zero breaking changes for historical customer vouchers in SQLite.
2. Full backward compatibility for order snapshots and audit logs.
3. Decoupled selection via `BICONNECT_CATALOG_MODE=BOT`.

---

## 4. Cross-System Verification Evidence

The 10 approved packages have been cross-verified across all application subsystems:
1. **Source Code (`backend/app/domain/packages.py`):** Verified.
2. **Ruijie User Group API (`GET /intl/usergroup/list/8141116`):** Verified 10/10 exact matches in Ruijie Cloud live.
3. **Pilot Batch Manifest (`ruijie_pilot_40_manifest.json`):** Verified 4 vouchers per each of the 10 approved packages.
4. **WhatsApp Customer Router (`backend/app/services/customer_router.py`):** Verified interactive menu navigation.
5. **Admin Dashboard API (`backend/app/api/admin.py`):** Verified inventory grouping and reconciliation.
6. **Automated Regression:** Verified across `TestBotPackagesReadiness` (4/4 PASS) and `PackageIntegrityTestSuite` (6/6 PASS).
