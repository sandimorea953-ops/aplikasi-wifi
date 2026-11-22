# BICONNECT M19.4 — SINGLE-VOUCHER WRITE PILOT APPROVAL MANIFEST (M20 PREPARATION)

**Status:** AUDITED & DRAFTED — ZERO EXECUTION GUARANTEE (WRITE PILOT PENDING)  
**Milestone:** M19.4 (Target Execution: M20)  
**Date:** 2026-11-22  
**Contract Reference:** Ruijie Cloud API Reference Manual V2.0.3 Section 2.3.1  
**Target Package:** `BOT_1HARI_5GB`  
**Approved Retail Price:** IDR 10,000  

---

## 1. Safety Non-Execution Guarantee

> [!CAUTION]
> **STRICT SAFETY POLICY:**  
> Under Milestone M19.4, **NO REAL VOUCHERS WERE CREATED OR MUTATED IN RUIJIE CLOUD**.  
> This document represents the formal pre-flight approval manifest and execution runbook for Milestone M20.  
> Live dispatch to `POST /service/api/open/auth/voucher/create/8141116` is **strictly blocked** until the operator explicitly authorizes execution.

---

## 2. Corrected Authentic Pilot Target Parameters

| Parameter | Value | Verification Source |
| :--- | :--- | :--- |
| **Network Group ID** | `8141116` | Pinned configuration (`BiConnect`, Asia Regional Cloud) |
| **Package Code** | `BOT_1HARI_5GB` | Operator-approved BOT catalog |
| **Actual User Group ID** | **`741675`** | Live API query `GET /intl/usergroup/list/8141116` |
| **Actual Auth Profile ID** | **`"96141211864576049075804115818652"`** | Live API query `GET /intl/usergroup/list/8141116` |
| **Quota** | `5120.0` MB (5 GB) | Cloud User Group profile |
| **Duration** | `1440` minutes (24 hours) | Cloud User Group profile |
| **Max Devices** | `1` HP | Cloud User Group profile |
| **Speed Limit (Down / Up)** | 5,120 kbps / 5,120 kbps (5 Mbps) | Cloud User Group profile |
| **Quantity** | **`1`** | Strict single-voucher pilot limit |
| **Provider Price Field** | `10.0` | Cloud User Group profile |
| **Approved Retail Price** | IDR 10,000 | Official BOT catalog invariant |
| **Planned Batch ID** | `PILOT-M20-20261122-W01` | Unique staged batch identifier |

---

## 3. Verified HTTP Request Schema

```http
POST https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create/8141116?token=d63dss0a81e4415a889ac5b78fsc904a&access_token={access_token} HTTP/1.1
Content-Type: application/json
Accept: application/json

{
  "quantity": 1,
  "profile": "96141211864576049075804115818652",
  "userGroupId": 741675,
  "remark": "BiConnect M20 Single Voucher Write Pilot"
}
```

### Response Field Extraction Rule
Ruijie Cloud Section 2.3.1 returns voucher codes under `codeNo` (distinct from `voucherCode` in getList):
```python
voucher_code = item.get("codeNo") or item.get("voucherCode")
```

---

## 4. Execution & Verification Protocol (M20 Runbook)

When authorized, the operator or automated executor will follow this 6-step protocol:

1. **Pre-Creation Inventory Fingerprint:**  
   Query `GET /service/api/open/auth/voucher/getList/8141116?start=0&pageSize=1` and record total cloud voucher count (baseline: 5,713).
2. **Dispatch Single-Voucher POST Request (`quantity = 1`):**  
   Execute exactly one request with a 15-second timeout.
3. **Ambiguous Timeout Handling:**  
   If an HTTP timeout or network disconnect occurs, **do not retry immediately**. Query `getList?start=0&pageSize=5` to check if a voucher was created with timestamp matching the request. Only retry if no voucher was created.
4. **Response Validation:**  
   Confirm `code: 0`, extract `codeNo` and provider UUID. Verify returned quota (`5120.0`) and duration (`1440`).
5. **Immediate Cloud Re-Verification:**  
   Query `getList?start=0&pageSize=1` to confirm total vouchers incremented from 5,713 to 5,714, and the new voucher appears at `start=0` with `status: "1"` (`UNUSED`).
6. **Encrypted Staging (No Automatic Production Ingestion):**  
   Save the newly created voucher to an isolated encrypted file `.private/ruijie_pilot_1_m20.json`. Do not import into production `/var/lib/biconnect/customer_vault.sqlite` without separate authorization.
