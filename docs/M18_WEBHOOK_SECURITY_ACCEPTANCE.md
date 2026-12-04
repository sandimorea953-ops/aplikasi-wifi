# BICONNECT M18 — WEBHOOK SECURITY ACCEPTANCE

**Milestone:** M18 — WhatsApp Live Recovery & Operational Readiness  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Domain:** `https://api.biconnect.click`  
**Endpoint:** `/webhooks/api-co-id/native`  
**Audit Date:** 2026-11-22  
**Status:** `SECURITY_ACCEPTED — DEFENSE_IN_DEPTH_VERIFIED`

---

## 1. Webhook Architecture Overview

BiConnect implements an enterprise multi-tier defense-in-depth architecture for ingesting incoming WhatsApp events from API.CO.ID and Meta Cloud API. Incoming requests pass through three strict filtering layers:

```
[Internet: API.CO.ID]
         │  (TLS 1.3 HTTPS)
         ▼
[Cloudflare Edge Tunnel]  ─── DDoS mitigation, WAF, Edge SSL
         │  (Encrypted Tunnel)
         ▼
[VPS: Cloudflared Daemon]
         │  (Loopback 127.0.0.1:8794)
         ▼
[VPS: Nginx Reverse Proxy]  ─── Host canonicalization, Anti-spoofing, Rate limit (30r/s), Max body 256KB
         │  (Loopback 127.0.0.1:8792)
         ▼
[VPS: FastAPI Webhook Controller]  ─── 64KB limit, Constant-Time HMAC-SHA256, WAMID Dedup, Durable Inbox
         │
         ├─── (Commit Raw Event) ──> SQLite: `inbound_wamid_dedup` / `api_co_id_pilot_inbox`
         └─── (Async Worker)      ──> `biconnect-worker` ──> `CustomerSessionRouter`
```

---

## 2. Security Controls Verification Matrix

| # | Security Control | Technical Implementation | Audit Findings & Verification | Status |
|---|---|---|---|---|
| **1** | **HTTPS Enforcement** | Cloudflare SSL Full (Strict) + TLS 1.3 + HSTS | Plain HTTP is automatically redirected to HTTPS at Cloudflare Edge. Unencrypted ingress to VPS is physically impossible. | **PASS** |
| **2** | **Exact Webhook URLs** | Nginx `location = /webhooks/api-co-id/native` | Rejects non-POST requests with `HTTP 404/405`. Rejects unmapped paths with default 404 catch-all. | **PASS** |
| **3** | **Cryptographic Signature** | Constant-time HMAC-SHA256 via `X-Webhook-Signature` | Header verified against UTF-8 raw request bytes using `hmac.compare_digest`. Requires exactly 64 hex characters. | **PASS** |
| **4** | **Invalid Signature Rejection** | FastAPI 401 Unauthorized | Missing signature -> 401; malformed format -> 401; mismatched signature -> 401. Tested in `test_api_co_id_webhook_endpoint.py`. | **PASS** |
| **5** | **Anti-Replay Protection** | SQLite WAMID Dedup (`WamidTracker`) | Messages indexed by WhatsApp Message ID (`wamid`). Duplicates within 86,400s (24h) return 200 idempotently without execution. | **PASS** |
| **6** | **Durable Inbox** | SQLite `api_co_id_pilot_inbox` / `customer_sessions` | Events committed to disk with WAL journaling before returning HTTP 200 to provider within <200ms. | **PASS** |
| **7** | **Durable Outbox** | SQLite `notification_outbox` / `api_co_id_pilot_outbox` | Append-only SQLite triggers enforce immutability. Worker pulls pending queue with exponential backoff. | **PASS** |
| **8** | **Payload Size Bounds** | Nginx: `256k`, FastAPI: `64k` | Requests exceeding 64 KB are terminated with `HTTP 413 Payload exceeds 64KB limit` before JSON parsing. | **PASS** |
| **9** | **Rate Limiting** | Dual-tier: Nginx `30r/s` + Application `CustomerRateLimiter` | Nginx throttles per-client burst requests; application throttles per-phone interaction storms. | **PASS** |
| **10** | **Logging Redaction** | `mask_phone()` and `mask_opaque_id()` | No full customer phone numbers, API keys, or raw HMAC secrets appear in stdout or disk logs. | **PASS** |
| **11** | **Crash / Restart Recovery** | Persistent SQLite WAL queue | Outbox worker automatically resumes pending `QUEUED` and `ACCEPTED` dispatches upon daemon restart. | **PASS** |
| **12** | **Loop & Echo Prevention** | Direction check (`data.direction == 'inbound'`) | Bot ignores its own outbound echoes and provider status receipt callbacks (`message.delivered`). | **PASS** |

---

## 3. Cryptographic Signature Authentication Mechanics

The signature validation in `backend/app/api/api_co_id_webhook.py` adheres to strict constant-time cryptographic standards:

```python
def verify_api_co_id_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: SecretStr | None,
) -> bool:
    if not signature_header or not secret:
        return False
    secret_bytes = secret.get_secret_value().encode("utf-8")
    expected = hmac.new(secret_bytes, raw_body, hashlib.sha256).hexdigest()
    sig_clean = signature_header.strip()
    if sig_clean.startswith("sha256="):
        sig_clean = sig_clean[7:]
    if not re.fullmatch(r"[a-fA-F0-9]{64}", sig_clean):
        return False
    return hmac.compare_digest(expected.lower(), sig_clean.lower())
```

### Key Security Properties:
1. **Raw Body Integrity:** HMAC is calculated over `await request.body()`, ensuring whitespace or encoding changes from JSON deserialization do not cause signature invalidation or smuggling attacks.
2. **Timing-Attack Immune:** `hmac.compare_digest` runs in execution time independent of the position of the first mismatching character, mitigating side-channel timing attacks.
3. **Format Enforcement:** Signatures that are not exactly 64 hexadecimal characters are rejected immediately prior to digest comparison.

---

## 4. Replay Prevention & Durable Deduplication

### 4.1 Storage & Cache Mechanics
- **In-Memory LRU Cache:** 20,000 entries with 24-hour TTL (`ttl_seconds = 86400.0`). Prevents disk I/O on rapid duplicate webhook delivery from provider retry storms.
- **SQLite Persistent Table (`inbound_wamid_dedup`):**
  ```sql
  CREATE TABLE IF NOT EXISTS inbound_wamid_dedup (
      wamid TEXT PRIMARY KEY,
      customer_phone TEXT,
      created_at TEXT NOT NULL
  );
  ```
- **Behavior on Duplicate:** When a duplicate WAMID is detected:
  1. The controller logs: `Duplicate WAMID <id> received, returning 200 OK (idempotent)`.
  2. HTTP `200 OK` is returned to the provider to satisfy delivery requirements.
  3. Processing terminates immediately. The FSM router is **not** called, and no outbox record is enqueued.

---

## 5. Network & Gateway Perimeter Hardening (Nginx & Cloudflare)

### 5.1 Host & Header Anti-Spoofing
The Nginx configuration on VPS (`/etc/nginx/sites-enabled/api.biconnect.click`) enforces defense against HTTP request smuggling and proxy header injection:
```nginx
if ($http_x_original_url != "") { return 403; }
if ($http_x_rewrite_url != "") { return 403; }
if ($http_x_forwarded_prefix != "") { return 403; }
if ($http_x_original_host != "") { return 403; }
if ($http_x_host != "") { return 403; }
if ($http_x_forwarded_host !~* "^(|api\.biconnect\.click)$") { return 403; }
if ($biconnect_api_loopback_spoof = 1) { return 403; }
```

### 5.2 Public Path Whitelisting
`api.biconnect.click` strictly exposes only necessary integration endpoints. All other paths fail closed:
- Public: `/health`, `/packages` (GET only)
- Commercial APIs (protected by STOP_SALE & API keys): `/orders`, `/payments/*`
- Signed Webhooks: `/webhooks/api-co-id/native`, `/api/v1/payments/doku/notify`, `/webhooks/meta`
- **Denied:** `/docs`, `/redoc`, `/openapi.json`, `/admin/*`, `/debug/*`, `/internal/*` (All return HTTP 404).

---

## 6. Synthetic Test Verification Results

All webhook security controls were verified using automated unit and integration tests:

| Test Module | Suite Name | Test Case | Result |
|---|---|---|---|
| `test_api_co_id_webhook_endpoint.py` | `ApiCoIdWebhookEndpointTests` | `test_missing_signature_rejected_401` | **PASS** |
| `test_api_co_id_webhook_endpoint.py` | `ApiCoIdWebhookEndpointTests` | `test_invalid_signature_rejected_401` | **PASS** |
| `test_api_co_id_webhook_endpoint.py` | `ApiCoIdWebhookEndpointTests` | `test_valid_signature_accepted_200` | **PASS** |
| `test_api_co_id_webhook_endpoint.py` | `ApiCoIdWebhookEndpointTests` | `test_payload_over_64kb_rejected_413` | **PASS** |
| `test_api_co_id_webhook_endpoint.py` | `ApiCoIdWebhookEndpointTests` | `test_duplicate_wamid_idempotent_200` | **PASS** |
| `test_native_webhook.py` | `NativeWebhookSuite` | `test_replay_attack_prevention` | **PASS** |
| `test_native_webhook.py` | `NativeWebhookSuite` | `test_constant_time_comparison` | **PASS** |
| `test_m15_1_whatsapp_reliability.py` | `M15ReliabilityTests` | `test_worker_recovery_from_sqlite_queue` | **PASS** |

**Summary:** 100% PASS rate across all webhook security test fixtures.

---

## 7. Operational Acceptance Sign-Off

The BiConnect WhatsApp Webhook ingestion pipeline is **fully secured and accepted for production operations**. It fulfills all enterprise reliability, rate limiting, and cryptographic requirements. Activation in production remains gated solely on Meta WABA restriction resolution (`BLK-WA`) and credential rotation (`BLK-04`).
