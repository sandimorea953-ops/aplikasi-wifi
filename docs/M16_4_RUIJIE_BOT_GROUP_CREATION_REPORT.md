# BICONNECT M16.4 — RUIJIE CLOUD BOT USER GROUP CREATION & PLATFORM AUDIT REPORT

**Target Platform:** Ruijie Cloud Asia (`https://cloud-as.ruijienetworks.com`)  
**Project:** BiConnect  
**Network Group ID:** 8141116 (Gateway EG310GH-P-E)  
**Section:** Autentikasi & Akun → Manajemen Pengguna → Tab Grup Pengguna  
**Date:** November 20, 2026  
**Status:** 4 CREATED & VERIFIED | 0 ALREADY_EXISTS | 0 FAILED | 6 BLOCKED (Ruijie Platform Hard Limit 20/20)

---

## 1. Executive Summary

Autonomous browser automation connected directly to the dedicated Chrome instance (`127.0.0.1:9222`, profile `D:\BiConnect-Browser-Automation`). 

- **Harga Field Scaling Verified:** The `Harga` input field represents thousands of Rupiah (`k IDR`), confirmed by legacy baseline groups (e.g., `8JAM_2GB` = `6` for Rp6.000). Scaled numeric values `5, 10, 20, 30, 50, 80, 100, 135, 150, 200` were applied.
- **Created & Persisted Groups:** Exactly **4** dedicated BOT user groups were created, saved, and reopened/re-inspected for parameter verification.
- **Ruijie Cloud Hard Quota Ceiling:** Ruijie Cloud enforces an invariant ceiling of **maximum 20 User Groups** per network group. The project already possessed **16 legacy groups**. Creating 4 new groups reached the maximum capacity of **20 / 20 groups**.
- **Blocked Groups:** When attempting to save the 5th group (`BOT_14HARI_50GB`), Ruijie Cloud returned the platform validation rejection:
  > **`"Jumlah maksimal grup pengguna yang diizinkan: 20."`**
- **Safety Compliance:**
  - 16 pre-existing legacy groups remained 100% untouched (zero modification, zero deletion).
  - Zero vouchers generated.
  - Zero alterations to captive portal, SSID, gateway, or network policies.

---

## 2. Audit Table of 10 Required BOT Groups

| # | Group Name | Quota | Duration | Max Devices | Bandwidth Limit | Scaled Price (k IDR) | Status | Persisted Details & Verification Evidence |
|---|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | 2 GB | 8 Jam (Kustom) | 1 | 5 Mbps Up / 5 Mbps Down | 5 (Rp 5.000) | **CREATED** | Persisted & re-inspected via edit modal. Duration: 8 Jam, Price: 5, Rate: 5M/5M. |
| 2 | `BOT_1HARI_5GB` | 5 GB | 1 Hari (24 Jam) | 1 | 5 Mbps Up / 5 Mbps Down | 10 (Rp 10.000) | **CREATED** | Persisted & re-inspected via edit modal. Duration: 1 Hari, Price: 10, Rate: 5M/5M. |
| 3 | `BOT_3HARI_15GB` | 15 GB | 3 Hari (Kustom) | 1 | 5 Mbps Up / 5 Mbps Down | 20 (Rp 20.000) | **CREATED** | Persisted & re-inspected via edit modal. Duration: 3 Hari, Price: 20, Rate: 5M/5M. |
| 4 | `BOT_7HARI_30GB` | 30 GB | 7 Hari (Kustom) | 1 | 5 Mbps Up / 5 Mbps Down | 30 (Rp 30.000) | **CREATED** | Persisted & re-inspected via edit modal. Duration: 7 Hari, Price: 30, Rate: 5M/5M. |
| 5 | `BOT_14HARI_50GB` | 50 GB | 14 Hari | 1 | 5 Mbps Up / 5 Mbps Down | 50 (Rp 50.000) | **BLOCKED** | Platform rejection: *"Jumlah maksimal grup pengguna yang diizinkan: 20."* |
| 6 | `BOT_30HARI_80GB` | 80 GB | 30 Hari | 1 | 5 Mbps Up / 5 Mbps Down | 80 (Rp 80.000) | **BLOCKED** | Reached 20/20 platform user group ceiling |
| 7 | `BOT_30HARI_100GB` | 100 GB | 30 Hari | 1 | 5 Mbps Up / 5 Mbps Down | 100 (Rp 100.000) | **BLOCKED** | Reached 20/20 platform user group ceiling |
| 8 | `BOT_30HARI_150GB_1HP` | 150 GB | 30 Hari | 1 | 5 Mbps Up / 5 Mbps Down | 135 (Rp 135.000) | **BLOCKED** | Reached 20/20 platform user group ceiling |
| 9 | `BOT_30HARI_150GB_2HP` | 150 GB | 30 Hari | 2 | 5 Mbps Up / 5 Mbps Down | 150 (Rp 150.000) | **BLOCKED** | Reached 20/20 platform user group ceiling |
| 10 | `BOT_30HARI_200GB_3HP` | 200 GB | 30 Hari | 3 | 5 Mbps Up / 5 Mbps Down | 200 (Rp 200.000) | **BLOCKED** | Reached 20/20 platform user group ceiling |

**Tally Summary:**
- **CREATED:** 4
- **ALREADY_EXISTS_VERIFIED:** 0
- **FAILED:** 0
- **BLOCKED:** 6 (Platform quota constraint)

---

## 3. Preserved 16 Legacy Groups (Untouched)

All 16 original groups are verified present and unaltered:
1. `test` (1 jam, 10 MB, 1 device, no price)
2. `2AKUN_140GB` (30 Hari, 140 GB, 2 devices, price 150)
3. `ThreeAccount` (30 Hari, Unlimited, 3 devices, price 20)
4. `21HARI` (3 Minggu, Unlimited, 1 device, price 95)
5. `Kantin` (30 Hari, custom, 5 devices, price 350)
6. `3HARI_12GB` (3 Hari, 12 GB, 1 device, price 22)
7. `OneAccount` (30 Hari, Unlimited, 1 device, price 100)
8. `TwoAccount` (30 Hari, Unlimited, 2 devices, price 150)
9. `PERWIRA` (Tak terbatas, Unlimited devices, price 0)
10. `1HARI_5GB` (1 Hari, 5 GB, 1 device, price 11)
11. `Admin` (Tak terbatas, 2 devices, price 0)
12. `8JAM_2GB` (8 Jam, 2 GB, 1 device, price 6)
13. `3AKUN_190GB` (30 Hari, 190 GB, 3 devices, price 200)
14. `7HARI_25GB` (1 Minggu, 25 GB, 1 device, price 40)
15. `14HARI_50GB` (2 Minggu, 50 GB, 1 device, price 65)
16. `30HARI_80GB` (30 Hari, 80 GB, 1 device, price 100)

Total active groups on Ruijie Cloud: **20 / 20** (16 legacy + 4 new BOT groups).

---

## 4. Evidence & Session Recordings

- **Viewport Screenshot Evidence:**  
  `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\.system_generated\steps\362\media_0.png`  
  Captures the 20 user groups on Ruijie Cloud, including `BOT_8JAM_2GB`, `BOT_1HARI_5GB`, `BOT_3HARI_15GB`, and `BOT_7HARI_30GB`.
- **Browser Execution Videos:**
  - `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\recording.mp4`
  - `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\recording_2.mp4`
  - `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\recording_3.mp4`
  - `C:\Users\CYBORG\.gemini\antigravity\brain\c54b4b62-7b88-47c3-aa14-ea35b9e99069\recording_4.mp4`

---

## 5. Operator Action Options

Because the platform strictly enforces a limit of 20 user groups per network group:
- **Option A (Decommission Obsolete Groups):** The operator identifies at least 6 legacy/test groups that are no longer in active use (e.g., `test`, or redundant groups) and grants explicit authorization to delete them. Once 6 slots are freed, the automation will immediately create the remaining 6 BOT groups (`BOT_14HARI_50GB` through `BOT_30HARI_200GB_3HP`).
- **Option B (Map to Existing Groups for Long-Duration Packages):** If the legacy groups (e.g. `14HARI_50GB`, `30HARI_80GB`) are already tied to active vouchers and cannot be deleted, BiConnect inventory mapping can associate the remaining 6 packages with the corresponding pre-existing groups without creating duplicate groups.
