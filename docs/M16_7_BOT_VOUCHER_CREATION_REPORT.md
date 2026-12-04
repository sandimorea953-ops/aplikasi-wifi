# BICONNECT M16.7 — BOT VOUCHER CREATION REPORT

**Target Platform:** Ruijie Cloud Asia (`https://cloud-as.ruijienetworks.com`)  
**Project:** `BiConnect` | **Network Group ID:** `8141116`  
**Gateway Model:** Ruijie Reyee `EG310GH-P-E`  
**Batch Tag:** `PILOT-M16.7-20261120-<GROUP>-B01`  
**Creation Date:** 20 November 2026  
**Status:** `VOUCHERS_40_OF_40_CREATED_AND_VERIFIED`  
**Visual Proof:** [pilot_voucher_creation.png](file:///C:/Users/CYBORG/.gemini/antigravity/brain/c54b4b62-7b88-47c3-aa14-ea35b9e99069/.system_generated/steps/954/media_0.png)

---

## 1. EXECUTIVE SUMMARY

In strict adherence to Milestone M16.7 specifications, exactly **40 new pilot vouchers** (4 vouchers $\times$ 10 dedicated BOT user groups) were created in Ruijie Cloud Asia via the authenticated Chrome browser session.

### Key Milestones Achieved:
1. **Accurate Baseline & Post-Creation Audit:**
   - **Baseline Voucher Count (Pre-Generation):** `5,674` vouchers.
   - **Post-Generation Voucher Count:** `5,714` vouchers ($5,674 + 40$).
   - Exact net delta: `+40` vouchers, confirming zero runaway creation and zero modification to legacy vouchers.
2. **Standardized Parameters Across All 10 BOT User Groups:**
   - Code length: `6` characters.
   - Character set: `Alfanumerik 0-9, a-z` (lowercase alphanumeric).
   - Voucher Status: `Tidak digunakan` (Unused).
   - Provenance Tracking: First Name / Alias field populated with tag `PILOT-M16.7-20261120-<GROUP>-B01`.
3. **Zero Mutation of Production Database:**
   - Live production database (`.private/customer_vault.sqlite`) remained completely untouched (0 pilot records).
4. **Strict Confidentiality:**
   - Plaintext voucher codes are securely preserved only in git-ignored vault export files (`.private/`). All public reports display masked identifiers (`RJ-***-<tail>`).

---

## 2. PILOT VOUCHER CREATION AUDIT TABLE

| # | BOT User Group | Quota | Duration | Max Devices | Price | Quantity | Batch Tag | Masked Code Samples | Ruijie Status |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | 2 GB | 8 Hours | 1 | Rp 5.000 | 4 | `PILOT-M16.7-20261120-BOT_8JAM_2GB-B01` | `RJ-***-3cpt`, `RJ-***-znre`, `RJ-***-yk8t`, `RJ-***-saya` | `Tidak digunakan` |
| 2 | `BOT_1HARI_5GB` | 5 GB | 24 Hours | 1 | Rp 10.000 | 4 | `PILOT-M16.7-20261120-BOT_1HARI_5GB-B01` | `RJ-***-urfd`, `RJ-***-pdvt`, `RJ-***-kvcg`, `RJ-***-uduu` | `Tidak digunakan` |
| 3 | `BOT_3HARI_15GB` | 15 GB | 3 Days | 1 | Rp 20.000 | 4 | `PILOT-M16.7-20261120-BOT_3HARI_15GB-B01` | `RJ-***-uay6`, `RJ-***-5agh`, `RJ-***-sf3h`, `RJ-***-pkmy` | `Tidak digunakan` |
| 4 | `BOT_7HARI_30GB` | 30 GB | 7 Days | 1 | Rp 30.000 | 4 | `PILOT-M16.7-20261120-BOT_7HARI_30GB-B01` | `RJ-***-pkae`, `RJ-***-yud2`, `RJ-***-fuhn`, `RJ-***-xjq3` | `Tidak digunakan` |
| 5 | `BOT_14HARI_50GB` | 50 GB | 14 Days | 1 | Rp 50.000 | 4 | `PILOT-M16.7-20261120-BOT_14HARI_50GB-B01` | `RJ-***-rceb`, `RJ-***-vhn7`, `RJ-***-ew5x`, `RJ-***-vffd` | `Tidak digunakan` |
| 6 | `BOT_30HARI_80GB` | 80 GB | 30 Days | 1 | Rp 85.000 | 4 | `PILOT-M16.7-20261120-BOT_30HARI_80GB-B01` | `RJ-***-fvw5`, `RJ-***-3qq4`, `RJ-***-zkq5`, `RJ-***-vnpx` | `Tidak digunakan` |
| 7 | `BOT_30HARI_100GB` | 100 GB | 30 Days | 1 | Rp 100.000 | 4 | `PILOT-M16.7-20261120-BOT_30HARI_100GB-B01` | `RJ-***-83js`, `RJ-***-27uy`, `RJ-***-km7d`, `RJ-***-in65` | `Tidak digunakan` |
| 8 | `BOT_30HARI_150GB_1HP`| 150 GB | 30 Days | 1 | Rp 135.000 | 4 | `PILOT-M16.7-20261120-BOT_30HARI_150GB_1HP-B01` | `RJ-***-jgnb`, `RJ-***-nzfb`, `RJ-***-ue5y`, `RJ-***-b6g6` | `Tidak digunakan` |
| 9 | `BOT_2AKUN_150GB` | 150 GB | 30 Days | 2 | Rp 150.000 | 4 | `PILOT-M16.7-20261120-BOT_2AKUN_150GB-B01` | `RJ-***-runp`, `RJ-***-vici`, `RJ-***-m6u5`, `RJ-***-gvhv` | `Tidak digunakan` |
| 10| `BOT_3AKUN_200GB` | 200 GB | 30 Days | 3 | Rp 200.000 | 4 | `PILOT-M16.7-20261120-BOT_3AKUN_200GB-B01` | `RJ-***-iqz7`, `RJ-***-txvg`, `RJ-***-i3jk`, `RJ-***-ext5` | `Tidak digunakan` |
| **TOTAL** | **10 Groups** | — | — | — | — | **40** | — | **40 Vouchers Verified** | **100% UNUSED** |

---

## 3. PROCEDURAL AUDIT & AUTOMATION VALIDATION

1. **Modal Form Navigation:**
   - Navigated to `Autentikasi & Akun` $\rightarrow$ `Voucher`.
   - Opened `Tambah Voucher` creation dialog.
   - Selected target User Group matching the canonical BOT package name.
   - Selected `Jenis Voucher`: Alfanumerik (0-9, a-z), Panjang: 6 karakter.
   - Injected unique Batch Remark: `PILOT-M16.7-20261120-<GROUP>-B01`.
   - Specified quantity: `4`.
   - Executed creation and verified dialog completion without timeout or platform error.
2. **Filter & Verification:**
   - Filtered voucher table by `Nama Depan` / batch tag.
   - Validated that exactly 4 records appeared for each user group.
   - Verified that all vouchers have status `Tidak digunakan`, expire timestamp set according to policy, and bindings mapped to network group `8141116`.

---

## 4. SECURITY & INTEGRITY ATTESTATION

- **Zero Accidental Overwrite:** No existing vouchers or configuration records were modified.
- **Zero Public Release:** No vouchers have been provisioned to external users or exposed on public channels.
- **Fail-Safe Preserved:** Core backend remains configured with `STOP_SALE=true` and mock transports.
