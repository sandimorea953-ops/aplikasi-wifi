# BICONNECT M20.1 — CONTROLLED WRITE PILOT REVALIDATION SPECIFICATION

**Document ID:** `DOC-M20-1-WRITE-PILOT-REVALIDATION-01`  
**Milestone:** M20.1  
**Status:** `READY_FOR_EXECUTION — QUARANTINE_PREREQUISITE_PENDING`  
**Date:** 2026-11-22  
**Target Package:** `BOT_1HARI_5GB`  
**Target Endpoint:** `POST https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create`  

---

## 1. Executive Summary

Milestone M20.1 revalidates the exact configuration, profile IDs, network constraints, and cryptographic safety boundaries for the upcoming controlled single-voucher write pilot.

Following the quarantine of stale record `INV-2883BB16AFAB` in production SQLite, the write engine is primed to execute exactly one provider request under strict physical and software controls:
- **Quantity:** Exactly 1 voucher (`quantity == 1` invariant)
- **Target Profile:** `BOT_1HARI_5GB` (Verified against live Ruijie Cloud hardware group `741675`)
- **Staging:** Isolated, air-gapped encrypted staging (zero injection into customer-facing tables)
- **Commercial Safety:** `STOP_SALE=true` strictly enforced

---

## 2. Target Profile & Parameter Verification

The target user group and authentication profile were audited via read-only Open API calls to ensure exact parity with live gateway `EG310GH-P-E`:

| Parameter | Backend Specification | Ruijie Cloud Hardware Verified Value | Status |
| :--- | :--- | :--- | :--- |
| **Package Code** | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | **VERIFIED** |
| **Network Group ID** | `8141116` (`BiConnect`) | `8141116` (`BiConnect`) | **VERIFIED** |
| **User Group ID** | `741675` | `741675` | **VERIFIED** |
| **Auth Profile ID** | `96141211864576049075804115818652` | `96141211864576049075804115818652` | **VERIFIED** |
| **Data Quota** | `5120 MB` (5 GB) | `5120 MB` | **VERIFIED** |
| **Duration** | `1440 min` (24 Hours) | `1440 min` | **VERIFIED** |
| **Device Limit** | `1 Device` | `1 Device` | **VERIFIED** |
| **Download Rate** | `5 Mbps` (5120 Kbps) | `5120 Kbps` | **VERIFIED** |
| **Upload Rate** | `5 Mbps` (5120 Kbps) | `5120 Kbps` | **VERIFIED** |
| **Catalog Price** | `10.0` (IDR 10,000) | `10.0` (IDR 10,000) | **VERIFIED** |
| **Voucher Quantity**| `1` | `1` | **VERIFIED** |

---

## 3. Provider Request & Response Contract

### 3.1 Outbound Request Contract
When dispatched, the write pilot will send the following exact payload to the Ruijie Open API:

```http
POST /service/api/open/auth/voucher/create HTTP/1.1
Host: cloud-as.ruijienetworks.com
Authorization: Bearer <30_DAY_ACCESS_TOKEN>
Content-Type: application/json

{
  "groupId": 8141116,
  "userGroupId": 741675,
  "authProfileId": "96141211864576049075804115818652",
  "quantity": 1,
  "customized": false
}
```

### 3.2 Expected Provider Response Contract
```json
{
  "code": 0,
  "msg": "OK.",
  "data": {
    "vouchers": [
      {
        "id": "<PROVIDER_GENERATED_UUID>",
        "voucherCode": "<6_CHAR_ALPHANUMERIC>",
        "userGroupId": 741675,
        "authProfileId": "96141211864576049075804115818652",
        "quota": 5120,
        "duration": 1440,
        "concurrentDevices": 1,
        "status": "0"
      }
    ]
  }
}
```

---

## 4. Multi-Layered Safety Invariants

### 4.1 Invariant 1: Concurrency File Lock
- A physical lock file (`/tmp/biconnect_ruijie_write.lock`) is acquired using non-blocking exclusive file semantics before preflight checks begin.
- If a lock is held by another process, execution fails immediately (`RuijieConcurrencyLockError`).
- The lock is guaranteed to release in a `finally` block upon completion, failure, or timeout.

### 4.2 Invariant 2: Zero Automatic Retries on Ambiguous Timeout
- Network timeouts (`httpx.TimeoutException`, `socket.timeout`) are caught and logged.
- The engine intentionally **does not retry**. A timed-out request may have been processed by Ruijie Cloud, and retrying would risk generating duplicate vouchers.
- The outcome is flagged as `AMBIGUOUS_TIMEOUT_REQUIRING_RECONCILIATION`.

### 4.3 Invariant 3: Air-Gapped Secure Staging
- The newly created voucher code is encrypted with **AES-256-GCM** immediately upon receipt.
- It is saved to an isolated file (`staged_vouchers.json`) with an HMAC-SHA256 integrity tag.
- The staged voucher has `is_sellable = False` and `customer_id = None`.
- Under no circumstances is the staged voucher inserted into `real_voucher_inventory` during the pilot.

### 4.4 Invariant 4: Commercial Protection
- Global safety flags `STOP_SALE=true` and `STOP_FILE` remain active.
- WhatsApp operates in `MOCK` mode; no messages can be sent to customers.
- DOKU payment integration remains in `DEFERRED_BY_OPERATOR` status.
