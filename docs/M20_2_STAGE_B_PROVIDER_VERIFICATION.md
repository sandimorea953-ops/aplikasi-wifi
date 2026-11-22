# BICONNECT M20.2 — STAGE B: INDEPENDENT PROVIDER VERIFICATION REPORT

**Document ID:** `DOC-M20-2-STAGE-B-VERIFICATION-01`  
**Milestone:** M20.2 Stage B  
**Status:** `M20_2_STAGE_B_SINGLE_VOUCHER_CREATION_VERIFIED`  
**Date:** 2026-11-22  
**Target Host:** Ruijie Cloud Controller `cloud-as.ruijienetworks.com`  
**Network Group ID:** `8141116` (`BiConnect`)  
**User Group ID:** `741675` (`BOT_1HARI_5GB`)  
**Newly Created Voucher UUID:** `ba2ae3bc6feb45f8b17d3d0317201f4a`  

---

## 1. Post-Creation Re-Query Methodology

In strict compliance with Milestone M20.2 Stage B safety rules, voucher creation success was **not** assumed from the HTTP POST response alone.

An independent read-only query was dispatched to Ruijie Cloud Open API immediately after the write:

```http
GET /service/api/open/auth/voucher/getList/8141116?userGroupId=741675&start=0&pageSize=100
```

---

## 2. Quantitative Inventory Reconciliation

| Metric | Pre-Creation Baseline | Post-Creation Observation | Delta | Invariant Evaluation |
|---|---|---|---|---|
| **User Group 741675 Voucher Count** | `4` | `5` | `+1` | Exactly one newly created voucher accounted for |
| **New UUID Detected** | None | `ba2ae3bc6feb45f8b17d3d0317201f4a` | 1 new UUID | UUID matches provider creation response |
| **Status of New Voucher** | N/A | `1` (`UNUSED`) | Valid | Ready on hardware gateway, zero sessions active |
| **Current Clients** | N/A | `0` | Expected | No hardware device authenticated yet |
| **Traffic Consumed** | N/A | `0.0 MB` | Clean | Fresh quota intact |

---

## 3. Qualitative Technical Parameter Verification

The newly created voucher record retrieved directly from the Ruijie Cloud live listing:

```json
{
  "uuid": "ba2ae3bc6feb45f8b17d3d0317201f4a",
  "voucherCode": "mn***df",
  "status": 1,
  "statusMeaning": "UNUSED",
  "quota": 5120.0,
  "usedQuota": 0.0,
  "timePeriod": 1440,
  "usedTime": 0,
  "maxClients": 1,
  "currentClients": 0,
  "packageName": "BOT_1HARI_5GB",
  "userGroupId": 741675,
  "userGroupName": "BOT_1HARI_5GB",
  "profileId": "96141211864576049075804115818652",
  "downloadRateLimit": 5120,
  "uploadRateLimit": 5120,
  "packagePrice": 10.0,
  "bindMac": 0,
  "disableStatus": 0
}
```

### Verification Findings:
1. **Network Group Alignment:** Group ID `8141116` confirmed.
2. **User Group Alignment:** User Group ID `741675` (`BOT_1HARI_5GB`) confirmed.
3. **Authentication Profile Alignment:** Profile ID `96141211864576049075804115818652` confirmed.
4. **Technical Quota & Duration:** `5,120.0 MB` (5 GB) and `1,440 min` (24 hours) confirmed.
5. **Bandwidth QoS Profile:** `5,120 Kbps` download and `5,120 Kbps` upload confirmed.
6. **Device Limitation:** `1 device` limit confirmed.
7. **Clean Unused State:** Status `1`, 0.0 MB consumed, 0 active clients.

---

## 4. Hardware Continuity Audit

Throughout the creation and verification of `ba2ae3bc6feb45f8b17d3d0317201f4a`:
- The in-use voucher `f152e95ddaa841899c59dbb09a5125e3` in user group `741679` (`BOT_7HARI_30GB`) continued serving active traffic on Gateway `EG310GH-P-E`.
- **Zero active Wi-Fi clients were disconnected.**
- **Zero hardware reboots or provisioning interrupts occurred.**
- Network operational state on live hardware remained 100% nominal.
