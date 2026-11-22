# BICONNECT M19.3 — SINGLE-VOUCHER AUTOMATIC CREATION PILOT PLAN (M20 PREPARATION)

**Status:** AUDITED & DRAFTED — ZERO EXECUTION GUARANTEE (WRITE PILOT PENDING)  
**Milestone:** M19.3 (Target Execution: M20)  
**Date:** 2026-11-22  
**Contract Reference:** Ruijie Cloud API Reference Manual V2.0.3 Section 2.3.1  
**Target Group:** `BOT_1HARI_5GB` (Group ID `888514`)  

---

## 1. Safety Non-Execution Guarantee

> [!CAUTION]
> **STRICT SAFETY POLICY:**  
> Under Milestone M19.3, **NO REAL VOUCHERS WERE CREATED OR MUTATED IN RUIJIE CLOUD**.  
> The automatic voucher creation endpoint has been audited and prepared at the architectural and unit-test level only.  
> Execution of a live 1-voucher write pilot is **strictly deferred to Milestone M20**, pending explicit operator sign-off.

---

## 2. API Contract Specification (Section 2.3.1)

### 2.1 Endpoint Contract

```http
POST https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create/8141116?token=d63dss0a81e4415a889ac5b78fsc904a&access_token={access_token} HTTP/1.1
Content-Type: application/json

{
  "quantity": 1,
  "profile": "888514",
  "userGroupId": 888514,
  "remark": "BiConnect M20 Single Voucher Write Pilot"
}
```

### 2.2 Critical Field Discrepancy Note

A key finding from our documentation and schema audit is that Ruijie Cloud uses **inconsistent field names across voucher endpoints**:
- In **Voucher Creation (Section 2.3.1)**: The generated voucher code is returned in the field **`codeNo`**.
- In **Voucher Listing (Section 2.3.3)**: The voucher code is returned in the field **`voucherCode`**.

The BiConnect voucher parser normalizes both fields:
```python
voucher_code = item.get("codeNo") or item.get("voucherCode")
```

### 2.3 Expected Response Envelope

```json
{
  "code": 0,
  "msg": null,
  "voucherData": {
    "list": [
      {
        "codeNo": "88851499",
        "password": "",
        "quota": 5120.0,
        "timePeriod": 1440,
        "status": "1",
        "createTime": 1795250000000
      }
    ]
  }
}
```

---

## 3. Single-Voucher Pilot Execution Protocol (For Future M20)

When explicit operator authorization is granted for Milestone M20, the pilot must adhere strictly to the following 6-step protocol:

1. **Preflight Health Check:**  
   Execute `GET /service/api/org/account/info` and `GET /service/api/open/auth/voucher/getList/8141116?start=0&pageSize=1` to confirm Ruijie Cloud Open API availability.
2. **Pre-Creation Inventory Fingerprint:**  
   Record current total cloud voucher count (baseline: 5,713).
3. **Execute Single-Voucher Creation (`quantity = 1`):**  
   Issue exactly one POST request targeting `BOT_1HARI_5GB` (Group `888514`).
4. **Immediate Idempotent Post-Verification:**  
   - Verify HTTP status `200` and response `code: 0`.
   - Extract `codeNo` and provider UUID.
   - Query `getList` immediately to confirm the newly created voucher appears at `start=0` with `status: "1"` (`UNUSED`).
5. **Zero-Mutation Database Ingestion:**  
   Import the single pilot voucher into `real_voucher_inventory` under a dedicated pilot batch ID (`PILOT-M20-001`) with SHA-256 hash validation.
6. **Post-Creation Summary Report:**  
   Log total vouchers (expected: 5,714) and provide redacted proof to the operator.
