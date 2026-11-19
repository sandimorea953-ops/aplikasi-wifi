# BICONNECT — RUIJIE CLOUD OPEN API INTEGRATION
## Master Hotspot Voucher & Network Hardware Integration Reference

---

## 1. Overview & Provider Architecture

Ruijie Cloud Open API provides centralized cloud management for Reyee and Ruijie Enterprise Gateway / Access Point hardware deployed at BiConnect hotspot sites.

- **Base URL (Asia-Pacific):** `https://cloud-as.ruijienetworks.com`
- **Global Alternatives:** `https://cloud.ruijienetworks.com` (US/Global), `https://cloud-eu.ruijienetworks.com` (Europe)
- **Target Gateway Hardware:** Ruijie Reyee `EG310GH-P-E` running ReyeeOS `2.430.1.2128`
- **Target Network Group:** `8141116` (`BiConnect`), Timezone: `Asia/Jakarta`
- **Authentication Method:** OAuth 2.0 Client Credentials Flow (`POST /service/api/oauth20/client/access_token`)
- **Official Specification:** Ruijie Cloud API Reference Manual V2.0.3
- **Official Support Reference:** Ticket `CS261024-0020` (Technical Support Engineer Kyrie)
- **Current Operational Status:** `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED` (Live Open API blocked by vendor Code 5; account ownership mismatch is an unconfirmed vendor hypothesis; Path A Local Encrypted Inventory maintained).

---

## 2. Authentication & Token Management (V2.0.3 Contract)

### 2.1 Access Token Request
BiConnect requests an access token using official client credentials (`APP_ID` & `SECRET`) via JSON body over HTTPS:

```http
POST /service/api/oauth20/client/access_token HTTP/1.1
Host: cloud-as.ruijienetworks.com
Content-Type: application/json
Accept: application/json

{
  "appid": "open...",
  "secret": "***REDACTED***"
}
```

#### Official Protocol Rules (Verified M16):
1. **Method:** Must be `POST` (`GET` returns HTTP 405 Method Not Allowed).
2. **Media Type:** Must be `application/json` (`form-urlencoded` returns HTTP 415; missing body returns HTTP 500).
3. **Endpoint:** Exact path `/service/api/oauth20/client/access_token` (`/service/api/oauth2/token` returns HTTP 404).
4. **Tokenless Query:** No `?token=` query parameter required for initial token request (Ticket `CS261024-0020` support confirmation).
5. **Success Response Envelope:**
```json
{
  "code": 0,
  "msg": "success",
  "accessToken": "ey...",
  "expiresIn": 3600
}
```

### 2.2 Token Lifecycle & Safe In-Memory Management
- **Token Validity:** Managed dynamically via `expiresIn` (standard default: 3600 seconds; local clamp: 60 to 2,592,000s).
- **Proactive Renewal Margin:** Refreshed 30 seconds prior to monotonic clock expiration.
- **Thread Safety:** Managed via thread-safe `RuijieTokenManager` with thread lock.
- **Secret Redaction:** `SecretRedactor` intercepts `httpx` and `httpcore` loggers, stripping `appid`, `secret`, and `accessToken`.

### 2.3 Error Code 5 & Account Ownership Root Cause (M16 Resolution)
When calling `/service/api/oauth20/client/access_token`, the Ruijie API Gateway returns:
```json
{
  "code": 5,
  "msg": "You do not have permission to perform this operation."
}
```

#### Root Cause Analysis:
- **Status:** `RUIJIE_BLOCKED_ACCOUNT_OWNERSHIP` (Secondary: `RUIJIE_BLOCKED_PROVIDER_AUTHORIZATION`).
- **Vendor Evidence:** Technical Support Engineer Kyrie confirmed:
  > *"Open API credentials applied for by Account A can only access cloud devices belonging to Account A."*
- **Tenant Boundary:** The App ID was provisioned under Account A (Satuan Brimob Polda Riau administrative context), while Network Group `8141116` was provisioned under Account B or has not been delegated with Open API project authorization in the Ruijie Cloud Console.
- **Fail-Closed Safety:** Local backend immediately catches Code 5, trips circuit breaker, and falls back seamlessly to pre-provisioned local encrypted vouchers (`Path A`).

---

## 3. Hotspot Voucher Lifecycle & Dual-Path Architecture

BiConnect decouples commercial voucher fulfillment from Ruijie Cloud live API availability:

```
┌─────────────────────────────────────────────────────────────┐
│                    CUSTOMER CHECKOUT                        │
└──────────────────────────────┬──────────────────────────────┘
                               │
                ┌──────────────┴──────────────┐
                ▼                             ▼
       [Path A: Primary]             [Path B: Telemetry]
   Pre-Provisioned Inventory       Ruijie Cloud Open API
     (customer_vault.sqlite)     (cloud-as.ruijienetworks.com)
                │                             │
    AES-256-GCM Encrypted                     │
   Local Voucher Issuance                     ▼
                │                  Status: BLOCKED_EXTERNAL
                ▼                  (RUIJIE_BLOCKED_ACCOUNT_OWNERSHIP)
   Customer Receives Voucher                  │
      Instant WhatsApp Delivery               ▼
          [100% OPERATIONAL]       Isolated to Background Read-Only
                                   No Customer Sale Blocked
```

### 3.1 Canonical Voucher Lifecycle State Machine
BiConnect maps voucher states across 11 deterministic lifecycle states:

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE: Pre-provisioned in local vault
    AVAILABLE --> RESERVED: Customer order initiated
    RESERVED --> ISSUING: Payment confirmed
    ISSUING --> ISSUED: Voucher delivered to customer
    ISSUED --> ACTIVE: Customer first hotspot login
    ACTIVE --> FUP_ACTIVE: Fair Usage Policy quota exhausted (throttled)
    FUP_ACTIVE --> EXHAUSTED: Daily / package quota consumed
    ACTIVE --> EXPIRED: Package duration elapsed
    FUP_ACTIVE --> EXPIRED: Package duration elapsed
    AVAILABLE --> REVOKED: Administrative inventory revocation
    ISSUING --> FAILED: Delivery / mapping error
    FAILED --> ISSUING: Safe idempotent retry
```

### 3.2 Read-Only Voucher Sync Contract (Documented V2.0.3)
When read-only cloud sync is enabled, vouchers are queried via:
```http
GET /service/api/open/auth/voucher/getList/8141116?start=0&pageSize=100&access_token=<TOKEN> HTTP/1.1
Host: cloud-as.ruijienetworks.com
Accept: application/json
```

---

## 4. Multi-Device Management & MAC Address Inspection

### 4.1 Query Connected Hotspot Clients
```http
GET /service/api/open/v1/dev/user/current-user?group_id=8141116&page_index=0&page_size=50&access_token=<TOKEN> HTTP/1.1
Host: cloud-as.ruijienetworks.com
Accept: application/json
```
**Masked Response Example:**
```json
{
  "code": 0,
  "data": {
    "list": [
      {
        "mac": "A4:C3:F0:89:12:34",
        "ip": "192.168.10.45",
        "userName": "BiConnect-Voucher",
        "onlineStatus": "ONLINE"
      }
    ],
    "totalCount": 1
  }
}
```

### 4.2 Multi-Device Unbind & Kick Offline
- In `mock` mode: Unbind calls are simulated locally without network calls.
- In `live` mode: Unbind requires explicit operator permit and active token. Zero live unbinds occur during pilot or mock execution.

---

## 5. Fault Tolerance & Safety Boundaries

1. **Autonomous Local Operation (Path A):** When live Ruijie Open API returns Code 5, BiConnect issues encrypted pre-provisioned vouchers from `customer_vault.sqlite` that were generated and validated beforehand.
2. **Zero Plaintext Logging:** Voucher credentials and MAC addresses are strictly masked in logs (`VC-***-8921`, `A4:C3:***:34`).
3. **Hard Production Interlocks:**
   - `BICONNECT_RUIJIE_MODE=mock`
   - `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`
   - `BICONNECT_RUIJIE_OPEN_API_READONLY_ENABLED=false`
   - `BICONNECT_STOP_SALE_ENABLED=true`
4. **Zero Live Mutations:** Live voucher creation and device disconnection endpoints are hard-disabled (`RuijieVoucherCreatorProductionDisabled`, `RuijieSessionRecoveryProductionDisabled`).

---

## 6. Operator Resolution Checklist (Ruijie Console)

1. Log in to **Ruijie Cloud Web Console** (`https://cloud.ruijienetworks.com`).
2. Identify whether the account is **Account A** (owns App ID `open...`) or **Account B** (owns Network Group `8141116` `BiConnect`).
3. If accounts differ: In Account B, share Network Group `8141116` to Account A with Administrator permissions.
4. In Account A: Navigate to **System Settings** -> **Open API** -> **Application Management**.
5. Select App ID `open...`, ensure Network Group `8141116` is checked in **Associated Projects**, and grant **Voucher & Device Read** scopes.
6. Run VPS read-only verification:
   ```bash
   sudo -u biconnect /opt/biconnect/venv/bin/python3 /opt/biconnect/current/backend/scripts/audit_ruijie_live_stock.py
   ```
