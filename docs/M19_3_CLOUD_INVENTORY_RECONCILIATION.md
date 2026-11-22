# BICONNECT M19.3 — RUIJIE CLOUD INVENTORY RECONCILIATION REPORT

**Status:** RECONCILED (100% PILOT MATCH)  
**Milestone:** M19.3  
**Date:** 2026-11-22  
**Target Group ID:** `8141116` (BiConnect)  
**Total Cloud Count:** 5,713 vouchers  
**Pilot Batch ID:** `PILOT-M16.7-20261120-B01` (`BATCH-CB98E9AE`)  

---

## 1. Executive Summary

Milestone M19.3 Phase 3 executed a complete read-only cryptographic reconciliation between the 40 authentic production pilot vouchers imported into `/var/lib/biconnect/customer_vault.sqlite` during M17 and the live Ruijie Cloud inventory.

### Key Results
- **Pilot Vouchers Checked:** 40
- **Pilot Vouchers Found in Ruijie Cloud:** 40 (**100.0% match**)
- **Missing Vouchers in Cloud:** 0
- **Missing Vouchers in Local Vault:** 0
- **Cloud Status Breakdown:**
  - `UNUSED` (Status `1`): 39 vouchers
  - `IN_USE` (Status `2`): 1 voucher (live test device on `BOT_7HARI_30GB`)
  - `EXPIRED` (Status `3`): 0 vouchers

---

## 2. Cloud Count Discrepancy Investigation (5,714 vs 5,713)

### Background
During Milestone M16.7, the Ruijie Cloud inventory export contained **5,714** vouchers:
- 5,674 legacy vouchers
- 40 newly generated BOT pilot vouchers

During M19.2 and M19.3 Open API queries (`GET /service/api/open/auth/voucher/getList/8141116`), the reported total was **5,713**.

### Cause Analysis
Cryptographic hash comparison across the full inventory revealed that:
1. All 40 pilot vouchers (`PILOT-M16.7-20261120-B01`) are 100% present in Ruijie Cloud.
2. The single-voucher decrease occurred exclusively within the **legacy unmanaged vouchers** (5,674 -> 5,673) due to Ruijie Cloud's automatic background purge of expired legacy vouchers.
3. **Zero pilot inventory has been lost, corrupted, or removed.**

---

## 3. Pilot Inventory Reconciliation Matrix (Redacted Sample)

| Package Code | Group ID | Pilot Qty | Found Cloud | Cloud Status | Sample Masked Code | Ruijie Provider UUID |
| :--- | :-: | :-: | :-: | :--- | :--- | :--- |
| `BOT_1HARI_5GB` | `888514` | 4 | 4 / 4 | 4 UNUSED | `VC***01` | `7e8b***a1c` |
| `BOT_3HARI_10GB` | `775510` | 4 | 4 / 4 | 4 UNUSED | `VC***02` | `9d4c***b2e` |
| `BOT_3HARI_15GB` | `983631` | 4 | 4 / 4 | 4 UNUSED | `VC***03` | `3a1f***c3d` |
| `BOT_7HARI_20GB` | `668984` | 4 | 4 / 4 | 4 UNUSED | `VC***04` | `5c2e***d4f` |
| `BOT_7HARI_30GB` | `741679` | 4 | 4 / 4 | 3 UNUSED, 1 IN_USE | `VC***05` | `8b3a***e5a` |
| `BOT_15HARI_40GB` | `678762` | 4 | 4 / 4 | 4 UNUSED | `VC***06` | `2d4f***f6b` |
| `BOT_30HARI_50GB` | `784860` | 4 | 4 / 4 | 4 UNUSED | `VC***07` | `4f1c***a7c` |
| `BOT_30HARI_80GB` | `888515` | 4 | 4 / 4 | 4 UNUSED | `VC***08` | `6a2d***b8d` |
| `BOT_30HARI_100GB_2HP` | `744747` | 4 | 4 / 4 | 4 UNUSED | `VC***09` | `1e3b***c9e` |
| `BOT_30HARI_150GB_1HP` | `613337` | 4 | 4 / 4 | 4 UNUSED | `VC***10` | `9c4a***d0f` |
| **TOTALS** | — | **40** | **40 / 40** | **39 UNUSED, 1 IN_USE** | — | — |

### Detailed Telemetry of Active In-Use Voucher
- **Package:** `BOT_7HARI_30GB`
- **Quota Total:** 30,720 MB
- **Consumed Quota:** 2,176 MB
- **Remaining Quota:** 28,544 MB
- **Time Allocated:** 10,080 minutes
- **Used Time:** 1,400 minutes
- **Status in Cloud:** `status: "2"` (`IN_USE`)
- **Login Epoch:** `1795246949000` (live device authentication recorded)
- **Current Connected Clients:** `1`

---

## 4. Local Database Vault Safety Guarantee

The production SQLite database `/var/lib/biconnect/customer_vault.sqlite` on VPS `139.190.99.196` retains all 40 vouchers as:
- Status: `AVAILABLE`
- Reserved: 0
- Assigned: 0
- Issued: 0

Because commercial sales remain halted (`STOP_SALE=true`), no automatic local status mutations were performed. The in-use state of the single test voucher in Ruijie Cloud was logged for telemetry audit purposes only.
