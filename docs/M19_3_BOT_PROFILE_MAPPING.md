# BICONNECT M19.3 — RUIJIE CLOUD BOT USER GROUP & PROFILE MAPPING

**Status:** SUPERSEDED & CORRECTED IN M19.4  
**Milestone:** M19.3 (Corrections in M19.4)  
**Date:** 2026-11-22  
**Target Group ID:** `8141116` (BiConnect, Asia Regional Cloud)  
**Gateway:** Ruijie Reyee EG310GH-P-E  

---

## 1. Executive Summary

During Milestone M19.3, a read-only audit of the Ruijie Cloud User Groups under Network Group `8141116` was performed.

> [!IMPORTANT]
> **SUPERSEDED & CORRECTED IN M19.4:**  
> The early draft matrix in M19.3 accidentally included synthetic profile IDs (`p_888514`) and non-approved package codes.  
> The table below has been corrected in accordance with [`docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md`](file:///c:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md) to reflect the exact 10 approved BOT packages and authentic 32-digit Ruijie Cloud `authProfileId` values.

---

## 2. Definitive 10-Package BOT Mapping Matrix (Corrected)

| # | Package Code | Ruijie User Group Name | Group ID | Actual Auth Profile ID | Quota (MB) | Duration (Mins) | Max HP | Speed (Down/Up) | Retail Price (IDR) | Cloud Price Field |
| :-: | :--- | :--- | :-: | :--- | :-: | :-: | :-: | :-: | :-: | :-: |
| 1 | `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | `741674` | `32950535561131570729195171460393` | 2,048 | 480 | 1 HP | 5 / 5 Mbps | Rp5,000 | `5.0` |
| 2 | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | `741675` | `96141211864576049075804115818652` | 5,120 | 1,440 | 1 HP | 5 / 5 Mbps | Rp10,000 | `10.0` |
| 3 | `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | `741676` | `08192626599380983348880610812841` | 15,360 | 4,320 | 1 HP | 5 / 5 Mbps | Rp20,000 | `20.0` |
| 4 | `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | `741679` | `45472609227312587331892947510437` | 30,720 | 10,080 | 1 HP | 5 / 5 Mbps | Rp30,000 | `30.0` |
| 5 | `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | `430316` | `07247026058832460718608003352989` | 51,200 | 20,160 | 1 HP | 5 / 5 Mbps | Rp50,000 | `50.0` |
| 6 | `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | `430305` | `40303967522470421851970081290112` | 81,920 | 43,200 | 1 HP | 5 / 5 Mbps | Rp80,000 | `80.0` |
| 7 | `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | `430317` | `35474051005060156522593662159232` | 102,400 | 43,200 | 1 HP | 5 / 5 Mbps | Rp100,000 | `100.0` |
| 8 | `BOT_30HARI_150GB_1HP` | `BOT_30HARI_150GB_1HP` | `613337` | `60513786496415563070459272184092` | 153,600 | 43,200 | 1 HP | 5 / 5 Mbps | Rp135,000 | `135.0` |
| 9 | `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | `656991` | `99959192905946466810623180274796` | 153,600 | 43,200 | 2 HP | 5 / 5 Mbps | Rp150,000 | `150.0` |
| 10 | `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | `430320` | `93226783096281228828121093287546` | 204,800 | 43,200 | 3 HP | 5 / 5 Mbps | Rp200,000 | `200.0` |

---

## 3. Implementation Verification in Codebase

The audited `user_group_id` values were formalized into `backend/app/domain/packages.py` under `BOT_PACKAGES`:
- Price integrity tests (`backend/tests/test_price_integrity.py`): **PASS**
- Package mapping tests (`backend/tests/test_packages.py`): **PASS**
- Zero price discrepancies detected across checkout, WhatsApp interactive menus, order snapshots, and database schemas.
