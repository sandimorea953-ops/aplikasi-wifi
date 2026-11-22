# BICONNECT M19.3 — REAL VOUCHER TELEMETRY SERVICE ACCEPTANCE

**Status:** ACCEPTED & TESTED  
**Milestone:** M19.3  
**Date:** 2026-11-22  
**Service:** `RuijieTelemetryService` (`backend/app/services/ruijie_telemetry_service.py`)  
**Test Suite:** `backend/tests/test_ruijie_telemetry_service.py` (6 PASS, 0 FAIL)  

---

## 1. Executive Summary

Milestone M19.3 Phase 4 establishes `RuijieTelemetryService` as BiConnect's production service for read-only voucher telemetry. The service interfaces directly with Ruijie Cloud Open API V2.0.3 Section 2.3.3 (`GET /service/api/open/auth/voucher/getList/{groupId}`) while enforcing strict customer ownership, in-memory TTL caching, single-flight request consolidation, Smart FUP integration, and resilient stale-cache fallback.

---

## 2. Field Specifications & Normalization Matrix

Ruijie Cloud API responses use vendor-specific formats that require strict normalization before presentation to customers or admins:

| Ruijie Cloud Field | Provider Data Type | BiConnect Normalized Field | Normalized Type / Unit | Normalization Logic |
| :--- | :--- | :--- | :--- | :--- |
| `voucherCode` | String | `voucher_code_masked` | String (`VC***01`) | PII masked for customer privacy |
| `uuid` | String | `uuid` | UUID / String | Provider primary key |
| `quota` | Number | `quota_mb` | Float (Megabytes) | Total quota in MB |
| `usedQuota` | Number | `used_quota_mb` | Float (Megabytes) | Consumed quota in MB |
| Calculated | — | `remaining_quota_mb` | Float (Megabytes) | `max(0.0, quota_mb - used_quota_mb)` |
| `timePeriod` | Integer | `duration_minutes` | Integer (Minutes) | Total validity period |
| `usedTime` | Integer | `used_time_minutes` | Integer (Minutes) | Consumed online minutes |
| Calculated | — | `remaining_time_minutes`| Integer (Minutes) | `max(0, timePeriod - usedTime)` |
| `status` | String (`"1"`, `"2"`, `"3"`) | `status` | Enum | `"1"` -> `UNUSED`<br>`"2"` -> `IN_USE`<br>`"3"` -> `EXPIRED` |
| `limitClients` | Integer | `max_clients` | Integer | Maximum device concurrency limit |
| `currentClients` | Integer | `current_clients` | Integer | Current online devices count |
| `createTime` | Millisecond Epoch | `create_time_iso` | ISO 8601 UTC String | `datetime.fromtimestamp(ms/1000, timezone.utc)` |
| `loginTime` | Millisecond Epoch | `login_time_iso` | ISO 8601 UTC String | Converted if `ms > 0`, else `None` |
| `expiryTime` | Millisecond Epoch | `expiry_time_iso` | ISO 8601 UTC String | Converted if `ms > 0`, else `None` |

---

## 3. High-Performance Caching & Concurrency Design

### 3.1 In-Memory TTL Cache (60 Seconds)
- **Key:** `SHA-256(voucher_code)`
- **TTL:** 60 seconds (monotonic clock)
- Eliminates provider query storms when customers repeatedly check voucher status.
- Cache hits resolve in `<0.01 ms` with zero network overhead.

### 3.2 Single-Flight Request Consolidation
- Thread-safe registry lock protects per-voucher mutexes.
- If multiple requests for the same voucher arrive simultaneously during a cache miss, exactly one HTTP request is dispatched to Ruijie Cloud.
- Subsequent threads await the in-flight result and consume the populated cache entry.

### 3.3 Graceful Stale Cache Fallback
- If Ruijie Cloud experiences network timeouts, transient 502/504 errors, or rate limits, the service inspects the expired cache.
- If a cached snapshot exists, it is returned with `is_stale=True`.
- This ensures customers receive their last known quota balance rather than an unhelpful error screen.

---

## 4. Smart FUP (Fair Usage Policy) Integration

The service feeds live consumption metrics directly into `SmartFupService`:
```python
fup_report = self.smart_fup.evaluate(
    package_code=matched_package_code,
    total_quota_mb=quota_mb,
    consumed_quota_mb=used_quota_mb,
)
```
The resulting telemetry object includes:
- `is_throttled`: Boolean flag indicating if speed degradation is active.
- `throttle_speed_mbps`: Throttled rate limit (if applied).
- `fup_tier`: Current Fair Usage tier.

---

## 5. Verification & Acceptance Testing

The unit test suite `backend/tests/test_ruijie_telemetry_service.py` executes 6 comprehensive test cases:

```
test_01_ownership_verification_blocks_unauthorized_customer ... ok
test_02_ownership_verification_permits_authorized_customer ... ok
test_03_ttl_cache_avoids_repeated_fetches ... ok
test_04_stale_cache_returned_on_fetch_failure ... ok
test_05_device_telemetry_returns_truthful_unknown ... ok
test_06_smart_fup_evaluation ... ok
----------------------------------------------------------------------
Ran 6 tests in 0.006s — OK (ALL 6 TESTS PASSED)
```
