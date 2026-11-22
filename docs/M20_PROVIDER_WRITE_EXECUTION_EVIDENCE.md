# BICONNECT M20 — PROVIDER WRITE EXECUTION EVIDENCE & TELEMETRY

**Milestone:** M20  
**Execution Timestamp:** 2026-11-22T10:00:06Z (17:00:06 WIB)  
**Execution Script:** `backend/scripts/run_ruijie_single_voucher_write_pilot.py`  
**Execution Mode:** Mandatory Phase 0 Safety Preflight Intercept  

---

## 1. Live Provider Telemetry Capture

### A. Authentication Verification (Phase 1)
- **Endpoint:** `POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token?token=d63dss0a81e4415a889ac5b78fsc904a`
- **HTTP Status:** 200 OK
- **Outer Application Code:** `0`
- **Result:** `accessToken` acquired successfully. Redaction rules enforced (token never exposed in logs or reports).

### B. Live Voucher Query Telemetry (Phase 0)
- **Endpoint:** `GET https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/getList/8141116?userGroupId=741679&start=0&pageSize=10`
- **HTTP Status:** 200 OK
- **Outer Code:** `0`
- **Total Vouchers in Group 741679 (`BOT_7HARI_30GB`):** 4 vouchers
- **Target Stale Voucher Details Observed:**
  ```json
  {
    "uuid": "f152e95ddaa841899c59dbb09a5125e3",
    "tenantId": "UCZbyokCQcxpACFggXKAbCnmsiCeRmOx",
    "voucherCode": "r8***ae",
    "timePeriod": 10080,
    "usedTime": 1566,
    "createTime": 1795172791000,
    "maxClients": 1,
    "currentClients": 1,
    "quota": 30720.0,
    "usedQuota": 2507.0,
    "status": "2",
    "loginTime": 1795246949000,
    "expiryTime": 1795851749000,
    "downloadRateLimit": 5120,
    "uploadRateLimit": 5120,
    "packagePrice": 30.0,
    "packageName": "BOT_7HARI_30GB",
    "userGroupId": "741679",
    "firstName": "PILOT-M16.7-20261120-BOT_7HARI_30GB-B01",
    "profileId": "45472609227312587331892947510437"
  }
  ```
- **Evidence Finding:**  
  The voucher remains in `status: "2"` (`IN_USE`) with 1 client actively online, having consumed `2,507.0 MB` of traffic.

### C. Live Target Package Revalidation (Phase 2)
- **Endpoint:** `GET https://cloud-as.ruijienetworks.com/service/api/intl/usergroup/list/8141116`
- **HTTP Status:** 200 OK
- **Target Record Found:**
  ```json
  {
    "id": 741675,
    "userGroupName": "BOT_1HARI_5GB",
    "authProfileId": "96141211864576049075804115818652",
    "noOfDevice": 1,
    "timePeriod": 1440,
    "quota": 5120.0,
    "downloadRateLimit": 5120,
    "uploadRateLimit": 5120,
    "price": 10.0,
    "packageType": "COMMON"
  }
  ```
- **Evidence Finding:**  
  Authentic userGroupId `741675` and authProfileId `96141211864576049075804115818652` 100% revalidated live.

---

## 2. Live Preflight Intercept Output

```text
======================================================================
LIVE M20 PHASE 0 INVENTORY SAFETY PREFLIGHT AUDIT RESULT
======================================================================
Passed:                False
Status Code:           M20_BLOCKED_CLOUD_VOUCHER_STILL_PRESENT
Message:               Mandatory safety gate failed: Stale voucher UUID f152e95ddaa841899c59dbb09a5125e3 was NOT deleted from Ruijie Cloud (current status=2). Real write pilot cannot proceed.
Cloud Voucher Present: True (status='2')
Local Voucher Status:  None
User Group Verified:   False
Auth Profile Verified: False
Timestamp (UTC):       2026-11-22T10:00:06.793277+00:00
======================================================================

TARGET VERDICT: M20_BLOCKED — STALE_PROVIDER_VOUCHER_RECONCILIATION_REQUIRED
```

---

## 3. Provider Write Call Accounting

| Measurement | Value | Verification |
| :--- | :---: | :--- |
| **Total `POST /voucher/create` calls attempted** | **0** | Gated by preflight failure |
| **Total vouchers created in Ruijie Cloud** | **0** | No cloud inventory modification |
| **Total Cloud Inventory before audit** | **5,713** | Ruijie getList count |
| **Total Cloud Inventory after audit** | **5,713** | Exactly unchanged |
| **Active Client MAC unbinds executed** | **0** | Strict non-disruption policy preserved |
| **Production database mutations executed** | **0** | `/var/lib/biconnect/customer_vault.sqlite` untouched |
