# BICONNECT M19.4 — AUTHENTIC RUIJIE CLOUD PROFILE MAPPING AUDIT

**Status:** AUDITED & VERIFIED (LIVE CLOUD)  
**Milestone:** M19.4  
**Date:** 2026-11-22  
**Observation Timestamp:** `2026-11-22T07:50:37Z`  
**Network Group ID:** `8141116` (`BiConnect`, Asia Regional Cloud)  
**Gateway Hardware:** Ruijie Reyee EG310GH-P-E  

---

## 1. Executive Summary

Milestone M19.4 executed a forensic audit directly against live Ruijie Cloud Open API V2.0.3 Section 2.7.1 (`GET /service/api/intl/usergroup/list/8141116?pageIndex=0&pageSize=50`) using verified Bearer credentials.

### Invalidation of Synthetic Identifiers
The markdown table presented in M19.3 (`docs/M19_3_BOT_PROFILE_MAPPING.md`) mistakenly contained synthetic identifiers (e.g., `888514`, `775510`, `p_888514`, `p_775510`). Those synthetic values have been **completely rejected and purged**. 

This document establishes the authentic, empirical 32-character numeric `authProfileId` values, individual `userGroupId` values, rate limits, and prices retrieved live from Ruijie Cloud.

---

## 2. Definitive Authentic BOT Profile Mapping Matrix

All 10 approved packages belong to Network Group **`8141116`**. Their individual user group attributes are documented below:

| # | Package Code | Ruijie User Group Name | Actual User Group ID | Actual Auth Profile ID (32-digit) | Quota (MB) | Duration (Mins) | Dev | Down / Up (kbps) | Provider Price | Approved Retail (IDR) |
| :-: | :--- | :--- | :-: | :--- | :-: | :-: | :-: | :-: | :-: | :-: |
| **1** | `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | `741674` | `32950535561131570729195171460393` | 2,048.0 | 480 | 1 | 5,120 / 5,120 | `5.0` | Rp5,000 |
| **2** | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | `741675` | `96141211864576049075804115818652` | 5,120.0 | 1,440 | 1 | 5,120 / 5,120 | `10.0` | Rp10,000 |
| **3** | `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | `741676` | `08192626599380983348880610812841` | 15,360.0 | 4,320 | 1 | 5,120 / 5,120 | `20.0` | Rp20,000 |
| **4** | `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | `741679` | `45472609227312587331892947510437` | 30,720.0 | 10,080 | 1 | 5,120 / 5,120 | `30.0` | Rp30,000 |
| **5** | `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | `430316` | `07247026058832460718608003352989` | 51,200.0 | 20,160 | 1 | 5,120 / 5,120 | `50.0` | Rp50,000 |
| **6** | `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | `430305` | `40303967522470421851970081290112` | 81,920.0 | 43,200 | 1 | 5,120 / 5,120 | `80.0` | Rp80,000 |
| **7** | `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | `430317` | `35474051005060156522593662159232` | 102,400.0 | 43,200 | 1 | 5,120 / 5,120 | `100.0` | Rp100,000 |
| **8** | `BOT_30HARI_150GB_1HP`| `BOT_30HARI_150GB_1HP`| `613337` | `60513786496415563070459272184092` | 153,600.0 | 43,200 | 1 | 5,120 / 5,120 | `135.0` | Rp135,000 |
| **9** | `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | `656991` | `99959192905946466810623180274796` | 153,600.0 | 43,200 | 2 | 5,120 / 5,120 | `150.0` | Rp150,000 |
| **10** | `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | `430320` | `93226783096281228828121093287546` | 204,800.0 | 43,200 | 3 | 5,120 / 5,120 | `200.0` | Rp200,000 |

---

## 3. Pre-Pilot Verification for `BOT_1HARI_5GB`

For the upcoming Milestone M20 write pilot, the verified parameters for `BOT_1HARI_5GB` are:
- **Network Group ID:** `8141116`
- **Actual User Group ID:** `741675`
- **Actual Auth Profile ID:** `"96141211864576049075804115818652"`
- **Voucher Quota:** `5120.0` MB
- **Voucher Duration:** `1440` minutes (24 hours)
- **Approved Retail Price:** IDR 10,000 (Cloud price: `10.0`)
- **Device Limit:** `1`
- **Rate Limit:** 5,120 kbps download / 5,120 kbps upload

Any invocation targeting `BOT_1HARI_5GB` must pass `userGroupId = 741675` and `profile = "96141211864576049075804115818652"`.
