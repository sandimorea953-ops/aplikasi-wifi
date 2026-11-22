# BICONNECT M19.4 — RUIJIE OPEN API TOKEN LIFECYCLE & RESPONSE CODE ACCEPTANCE

**Status:** ACCEPTED & TESTED  
**Milestone:** M19.4  
**Date:** 2026-11-22  
**Implementation:** `RuijieTokenManager` & `RuijieOpenApiClient` (`backend/app/integrations/ruijie_open_api/client.py`)  
**Test Suite:** `backend/tests/test_voucher_eligibility_and_quarantine.py`  

---

## 1. Executive Summary

Milestone M19.4 conducted a technical audit of Ruijie Cloud Open API V2.0.3 response codes to ensure that `RuijieTokenManager` and `RuijieOpenApiClient` refresh tokens **strictly on documented token invalidation events**.

Prior to M19.4, `RuijieOpenApiClient._exchange` attempted token refresh on vendor codes `(2, 4)`. Forensic audit and live gateway probing revealed that **Code 2 represents a Parameter Error**, not token expiration. Refreshing on Code 2 causes unnecessary token reacquisition and creates retry churn.

Under M19.4, token refresh logic is corrected to handle **Code 3 (Login Timeout)**, **Code 4 (Token Invalid/Expired)**, and **HTTP 401 (Auth Rejected)** exclusively.

---

## 2. Ruijie Cloud Open API Response Code Table

| Response Code | Official Vendor Meaning | Token Refresh Permitted? | Architectural Handling in BiConnect |
| :-: | :--- | :-: | :--- |
| **`0`** | **Operation Succeeded (`OK.`)** | No | Return JSON payload directly. |
| **`1`** | **General System Error** | No | Raise `RuijieApiError('API_REJECTED')`. Do not refresh token. |
| **`2`** | **Parameter Error (`Invalid parameter`)** | **FORBIDDEN (NO)** | Raise `RuijieApiError('API_REJECTED', vendor_code=2)`. Refreshing token will NOT resolve parameter errors. |
| **`3`** | **Login Timeout (`Session timed out`)** | **YES** | Invalidate cached token; re-authenticate via OAuth endpoint and retry once. |
| **`4`** | **Access Token Expired / Invalid** | **YES** | Invalidate cached token; re-authenticate via OAuth endpoint and retry once. |
| **`5`** | **Permission Denied / System Inner Error** | **FORBIDDEN (NO)** | Raise `RuijieApiError('API_REJECTED', vendor_code=5)`. Do not enter retry loops for missing permissions. |
| **`HTTP 401`**| **Unauthorized** | **YES** | Invalidate token and re-acquire once. |

---

## 3. Token Lifecycle & Concurrency Invariants

### 3.1 Mandatory Bootstrap Query Token
Every OAuth request to `POST /service/api/oauth20/client/access_token` must include:
$$\mathbf{token=d63dss0a81e4415a889ac5b78fsc904a}$$
Omission routes the request to an unrouted edge handler emitting Code 5.

### 3.2 Maximum Lifetime vs Inactivity Timeout
1. **Absolute Lifetime Ceiling:** Ruijie Cloud tokens have a 30-day maximum lifetime.
2. **Sliding Inactivity Timeout:** Ruijie Cloud expires tokens if no API calls occur within 30 minutes.
3. **BiConnect Conservative Modeling:** `inactivity_ttl` is configured to **25 minutes (1,500 seconds)**, providing a 5-minute safety window to preempt provider session dropouts.

### 3.3 Single-Flight Concurrency
Token acquisition is protected by `threading.Lock()`. If multiple worker threads or background tasks simultaneously encounter an expired token, exactly one thread executes the POST exchange while other threads await the refreshed token.

### 3.4 Bounded Retries & Redaction
- Read requests (`GET`) allow at most 1 automatic retry following token refresh (`attempts = 2`).
- Mutating requests (`POST`) are strictly bounded to `attempts = 1` to prevent duplicate operations under ambiguous network timeouts.
- Access tokens and secrets are wrapped in `SecretStr` and redacted in all application logging.

---

## 4. Test Verification

In `backend/tests/test_voucher_eligibility_and_quarantine.py`, `test_06_token_refresh_only_on_documented_token_failures` verifies:
- Vendor Code 4 triggers token invalidation and successful re-request.
- Vendor Code 3 triggers token invalidation and successful re-request.
- Vendor Code 2 raises `RuijieApiError(vendor_code=2)` with **zero token refresh**.
- Vendor Code 5 raises `RuijieApiError(vendor_code=5)` with **zero token refresh**.
All assertions pass.
