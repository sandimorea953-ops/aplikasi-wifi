# BICONNECT M16.5 — RUIJIE CLOUD BOT USER GROUP AUDIT & VERIFICATION REPORT

**Target Platform:** Ruijie Cloud Asia (`https://cloud-as.ruijienetworks.com`)  
**Project:** BiConnect  
**Network Group ID:** 8141116 (Gateway EG310GH-P-E)  
**Section:** Autentikasi & Akun → Manajemen Pengguna → Tab Grup Pengguna  
**Inspection Date:** November 20, 2026  
**Inspection Mode:** Strictly READ-ONLY (Zero write / save / delete / edit operations executed)  
**Final Verification Status:** `BOT_GROUPS_VERIFICATION_PARTIAL`  

---

## 1. Executive Summary

Following milestone M16.4 where automated bot group provisioning reached Ruijie Cloud's platform quota limit (20 / 20 groups), the operator manually decommissioned obsolete legacy groups and created the remaining BOT user groups directly in the Ruijie Cloud administrative console.

An independent, strictly **READ-ONLY** audit was conducted via the dedicated Chrome automation session (`127.0.0.1:9222`, profile `D:\BiConnect-Browser-Automation`). The audit refreshed the User Groups directory, inspected each user group's configuration modal (opening the card dialog and closing it via `Batalkan`/`Close` without modifying or saving any data), verified all parameters against the canonical engineering specification, recorded remaining legacy groups, and captured visual screenshot evidence.

### Verification Outcome:
- **Total User Groups on Platform:** **19** (below the 20-group platform limit).
- **Fully Verified Exact Matches:** **6 of 10** BOT groups.
- **Groups with Discrepancies:** **4 of 10** groups (1 duration discrepancy, 1 price discrepancy, 2 alias naming discrepancies).
- **Status Classification:** **`BOT_GROUPS_VERIFICATION_PARTIAL`**

---

## 2. Expected vs. Actual Comparison Matrix

| # | Expected Group Name | Actual Name in Ruijie | Quota (Exp / Act) | Duration (Exp / Act) | Concurrent Devices | Bandwidth Limit (Up / Down) | Price k IDR (Exp / Act) | Audit Result | Detailed Discrepancy Analysis |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | 2 GB / 2 GB | 8 Jam / 8 Jam (Kustom) | 1 / 1 | 5 Mbps / 5 Mbps | 5 / 5 (Rp 5.000) | **MATCH** | Exact match on all parameters. |
| 2 | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | 5 GB / 5 GB | 24 Jam / 1 Hari | 1 / 1 | 5 Mbps / 5 Mbps | 10 / 10 (Rp 10.000) | **MATCH** | Exact match on all parameters. |
| 3 | `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | 15 GB / 15 GB | 3 Hari / 3 Hari (Kustom) | 1 / 1 | 5 Mbps / 5 Mbps | 20 / 20 (Rp 20.000) | **MATCH** | Exact match on all parameters. |
| 4 | `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | 30 GB / 30 GB | 7 Hari / 1minggu (7 Hari) | 1 / 1 | 5 Mbps / 5 Mbps | 30 / 30 (Rp 30.000) | **MATCH** | Exact match on all parameters (Ruijie UI uses '1minggu'). |
| 5 | `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | 50 GB / 50 GB | 14 Hari / 2minggu (14 Hari) | 1 / 1 | 5 Mbps / 5 Mbps | 50 / 50 (Rp 50.000) | **MATCH** | Exact match on all parameters (Ruijie UI uses '2minggu'). |
| 6 | `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | 80 GB / 80 GB | 30 Hari / 30 Hari | 1 / 1 | 5 Mbps / 5 Mbps | 80 / **100** | **DISCREPANCY** | **Price Mismatch:** Saved as `100` (Rp 100.000) instead of `80` (Rp 80.000). Identical to 100 GB pricing. |
| 7 | `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | 100 GB / 100 GB | 30 Hari / **1minggu** | 1 / 1 | 5 Mbps / 5 Mbps | 100 / 100 (Rp 100.000) | **DISCREPANCY** | **Duration Mismatch:** Saved as `1minggu` (7 Hari) instead of `30 Hari`. Customers purchasing 100 GB would expire in 7 days! |
| 8 | `BOT_30HARI_150GB_1HP` | `BOT_30HARI_150GB_1HP` | 150 GB / 150 GB | 30 Hari / 30 Hari | 1 / 1 | 5 Mbps / 5 Mbps | 135 / 135 (Rp 135.000) | **MATCH** | Exact match on all parameters. |
| 9 | `BOT_30HARI_150GB_2HP` | `BOT_2AKUN_150GB` | 150 GB / 150 GB | 30 Hari / 30 Hari | 2 / 2 | 5 Mbps / 5 Mbps | 150 / 150 (Rp 150.000) | **DISCREPANCY** | **Name Alias:** Created under name `BOT_2AKUN_150GB`. All functional parameters (150GB, 30d, 2 HP, 150k) match. |
| 10 | `BOT_30HARI_200GB_3HP` | `BOT_3AKUN_200GB` | 200 GB / 200 GB | 30 Hari / 30 Hari | 3 / 3 | 5 Mbps / 5 Mbps | 200 / 200 (Rp 200.000) | **DISCREPANCY** | **Name Alias:** Created under name `BOT_3AKUN_200GB`. All functional parameters (200GB, 30d, 3 HP, 200k) match. |

---

## 3. Legacy Groups Reconciliation & Platform Limit Audit

The platform hard limit is **maximum 20 User Groups** per Network Group.

### Current Breakdown:
- **BOT Groups Present:** 10 groups
- **Retained Legacy Groups:** 9 groups
- **Total Active Groups:** **19 groups** (1 available slot under the 20-group ceiling)

### Retained Legacy Groups (9 groups):
1. `test` — 10 MB, 1 jam, 1 device, 5M/5M rate limit, no price
2. `Kantin` — Custom quota, 30 Hari, 5 devices, 2M/2M rate limit, price 350
3. `3HARI_12GB` — 12 GB, 3 Hari, 1 device, 5M/5M rate limit, price 22
4. `OneAccount` — Unlimited quota, 30 Hari, 1 device, 5M/5M rate limit, price 100
5. `TwoAccount` — Unlimited quota, 30 Hari, 2 devices, 5M/5M rate limit, price 150
6. `PERWIRA` — Unlimited quota, unlimited duration, unlimited devices, unlimited rate limit, price 0
7. `1HARI_5GB` — 5 GB, 1 Hari, 1 device, 5M/5M rate limit, price 11
8. `Admin` — Unlimited quota, unlimited duration, 2 devices, unlimited rate limit, price 0
9. `8JAM_2GB` — 2 GB, 8 Jam, 1 device, 5M/5M rate limit, price 6

### Decommissioned / Replaced Legacy Groups (7 groups):
The operator successfully freed 7 group slots by removing or replacing:
1. `2AKUN_140GB` (Replaced by `BOT_2AKUN_150GB`)
2. `3AKUN_190GB` (Replaced by `BOT_3AKUN_200GB`)
3. `7HARI_25GB` (Replaced by `BOT_7HARI_30GB`)
4. `14HARI_50GB` (Replaced by `BOT_14HARI_50GB`)
5. `30HARI_80GB` (Replaced by `BOT_30HARI_80GB`)
6. `ThreeAccount` (Deleted)
7. `21HARI` (Deleted)

---

## 4. Operator Remediation Action Items

To reach full `BOT_GROUPS_10_OF_10_VERIFIED` status, the operator should make two quick manual parameter corrections in Ruijie Cloud:

1. **Fix Duration on `BOT_30HARI_100GB`:**
   - Open edit modal for `BOT_30HARI_100GB`.
   - Change `Periode` dropdown from `1minggu` to `30 Hari`.
   - Save.
   - *Severity: Critical (users purchasing this package would receive 7 days instead of 30 days).*

2. **Fix Price on `BOT_30HARI_80GB`:**
   - Open edit modal for `BOT_30HARI_80GB`.
   - Change `Harga` textbox from `100` to `80`.
   - Save.
   - *Severity: Commercial (80GB package is currently priced identically to the 100GB package at Rp 100.000).*

3. **Backend Alias Alignment (Optional vs. Rename):**
   - Either the operator renames `BOT_2AKUN_150GB` $\rightarrow$ `BOT_30HARI_150GB_2HP` and `BOT_3AKUN_200GB` $\rightarrow$ `BOT_30HARI_200GB_3HP` in Ruijie Cloud, OR BiConnect's catalog maps `BOT_2AKUN_150GB` and `BOT_3AKUN_200GB` as official group aliases for the 2HP and 3HP packages.

---

## 5. Preparation for Pilot Voucher Import Phase (40 Vouchers)

As part of the upcoming controlled pilot, exactly **4 vouchers per BOT group** (total **40 physical vouchers**) will be generated in Ruijie Cloud and imported into BiConnect's encrypted inventory vault.

### 5.1 Batch Identifier Specification
To maintain strict auditability, idempotency, and provenance, the pilot import must use the following structured batch identifier:
```text
PILOT-M16.5-20261120-<GROUP_NAME>-B01
```
Examples:
- `PILOT-M16.5-20261120-BOT_8JAM_2GB-B01`
- `PILOT-M16.5-20261120-BOT_1HARI_5GB-B01`
- `PILOT-M16.5-20261120-BOT_2AKUN_150GB-B01`

### 5.2 Secure Manual XLSX Export & Ingestion Workflow
1. **Operator Export:** In Ruijie Cloud (`Voucher` tab), generate 4 vouchers for each group with batch note `PILOT_M16_5` and export as `.xlsx`.
2. **Encrypted Ingestion:** Use BiConnect's encrypted import tool (`scripts/import_ruijie_vouchers.py` / CLI):
   ```bash
   python scripts/import_ruijie_vouchers.py --file .private/ruijie_export_pilot_40.xlsx --batch-id PILOT-M16.5-20261120-B01
   ```
3. **Zero Plaintext Invariant:**
   - Vouchers are encrypted with AES-256-GCM / Fernet prior to database persistence.
   - The unencrypted source `.xlsx` file must never be committed to Git and must be purged from disk immediately post-ingestion.
4. **Preflight Deduplication & Constraint Verification:**
   - Preflight check verifies that zero voucher codes already exist in `vouchers_inventory`.
   - Verifies 6-character alphanumeric pattern `[a-z0-9]{6}` and password consistency.
   - Verifies mapping to the 10 canonical BOT groups.
5. **Atomic Reservation Protection:**
   - Compare-and-Swap (CAS) atomic reservation ensures concurrent checkout requests never double-allocate the same voucher code.
   - Fulfilled vouchers bound to paid orders are permanently protected against expiry release.

---

## 6. Verification Artifacts & Evidence Files

- **Audit Screenshot:**  
  `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\.system_generated\steps\461\media_0.png`  
  *Displays Ruijie Cloud User Groups list with all 19 active groups.*
- **Session Video Recordings:**  
  `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\recording_5.mp4`
- **Safety Boundaries Active:**
  - `STOP_SALE=true`
  - Ruijie Provider Mode: `MOCK`
  - WhatsApp Provider Mode: `MOCK`
  - DOKU Provider Mode: `sandbox`
