# BICONNECT M19.3 — RUIJIE OPEN API REAL INTEGRATION ARCHITECTURE

**Status:** APPROVED & VERIFIED (READ-ONLY)  
**Milestone:** M19.3  
**Date:** 2026-11-22  
**Workstream:** WS29 (Ruijie Open API Real Integration & Inventory Reconciliation)  
**Security Clearance:** Production Read-Only / Live Telemetry Ready  

---

## 1. Executive Summary

Milestone M19.3 operationalizes the breakthrough finding of M19.2 (the mandatory query parameter `token=d63dss0a81e4415a889ac5b78fsc904a` documented in Ruijie Cloud API Reference Manual V2.0.3 Section 2.1.1) into the permanent BiConnect production software baseline.

Previously, authentication attempts failed with application-level `code: 5` (`system inner error`) because the OAuth token endpoint required this query marker. With the marker configured, authentication succeeds reliably with `code: 0`, yielding a 32-character Bearer access token (`IoQ1***3IGC`).

This document details the production integration architecture, token lifecycle management, single-flight caching, error recovery, and security boundaries.

---

## 2. Authentication Architecture & Token Lifecycle

### 2.1 Verified OAuth Endpoint Contract

```http
POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token?token=d63dss0a81e4415a889ac5b78fsc904a HTTP/1.1
Content-Type: application/json

{
  "appid": "39942a632009228807a2a07c37617b01",
  "secret": "********************************"
}
```

- **Host:** `cloud-as.ruijienetworks.com` (Asia Regional Cloud)
- **Path:** `/service/api/oauth20/client/access_token`
- **Mandatory Query Parameter:** `token=d63dss0a81e4415a889ac5b78fsc904a`
- **Method:** `POST`
- **Payload:** JSON containing `appid` and `secret`
- **Response:**
  ```json
  {
    "code": 0,
    "msg": null,
    "access_token": "IoQ1***3IGC",
    "expires_in": null,
    "token_type": "Bearer"
  }
  ```

### 2.2 Token Lifecycle & Inactivity Timeout Modeling

Ruijie Cloud Open API V2.0.3 defines two overlapping token expiration constraints:
1. **Absolute Maximum Lifetime:** 30 days from creation.
2. **Sliding Inactivity Timeout:** 30 minutes without API invocation causes token invalidation.

To ensure uninterrupted service and zero wasted token creation requests, `RuijieTokenManager` in `backend/app/integrations/ruijie_open_api/client.py` models these constraints conservatively:

| Parameter | Ruijie Cloud Value | BiConnect Implemented Value | Design Justification |
| :--- | :--- | :--- | :--- |
| **Max Lifetime** | 30 days | 30 days (`2,592,000` s) | Hard ceiling matches vendor policy. |
| **Inactivity TTL** | 30 minutes | 25 minutes (`1,500` s) | 5-minute safety margin prevents in-flight timeout races. |
| **Concurrency Guard** | Single-threaded | `threading.Lock()` | Eliminates stampede on concurrent worker requests. |
| **Error Auto-Refresh** | N/A | Vendor codes `2` & `4` | Proactively purges invalid/expired token and re-acquires. |
| **Retry Bound** | Unlimited | Bounded: max 2 attempts | Prevents cascading hangs under provider outages. |

### 2.3 Configuration Management

The mandatory query token and pinned tenant ID are formalized across application configuration:
- `backend/app/core/config.py`:
  - `ruijie_open_api_bootstrap_marker: SecretStr = SecretStr("d63dss0a81e4415a889ac5b78fsc904a")`
  - `ruijie_open_api_expected_tenant_id: str = "UCZbyokCQcxpACFggXKAbCnmsiCeRmOx"`
- `.private/ruijie_api.env`:
  - `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER=d63dss0a81e4415a889ac5b78fsc904a`
  - `BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID=UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`

---

## 3. Production Service Integration

### 3.1 `RuijieTelemetryService`

Located at `backend/app/services/ruijie_telemetry_service.py`, this service provides read-only voucher telemetry to WhatsApp routers and admin panels:

1. **Strict Customer Ownership Gate:**  
   Every query by a customer phone requires verification against `customer_vouchers` and `customer_orders`. Attempted cross-tenant access raises `PermissionError` immediately.
2. **In-Memory TTL Caching:**  
   Voucher telemetry results are cached in-memory with a 60-second TTL keyed by `SHA-256(voucher_code)`. Repeated queries within the TTL are served in `<1ms` without network overhead.
3. **Single-Flight Concurrency Control:**  
   Per-voucher mutex locks ensure only one HTTP request is dispatched to Ruijie Cloud when cache misses occur concurrently.
4. **Stale Cache Graceful Degradation:**  
   If Ruijie Cloud experiences network timeouts or provider 5xx errors, the service returns the last valid telemetry snapshot flagged with `is_stale=True`.
5. **Truthful Device Correlation:**  
   Because Ruijie Open API V2.0.3 provides no foreign key between connected client MAC addresses (`/current-user`) and voucher records (`/voucher/getList`), the service reports `UNKNOWN` for MAC associations, maintaining device binding truthfulness in BiConnect's durable vault.

### 3.2 Read-Only Safety Interlocks

All write and mutating operations remain strictly disabled:
- `STOP_SALE=true` remains active in production configuration.
- Automatic voucher generation (`POST /service/api/open/auth/voucher/create/{groupId}`) is locked and requires explicit operator authorization.
- Zero client kick or MAC unbind requests are dispatched to Ruijie Cloud.
