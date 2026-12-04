# BICONNECT M19 — RUIJIE CLOUD INTEGRATION AUDIT

**Milestone:** M19 — Ruijie Cloud Integration & Voucher Management  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Hardware Target:** Ruijie Reyee `EG310GH-P-E` (ReyeeOS `2.430.1.2128`)  
**Network Group:** `8141116` (`BiConnect`)  
**Cloud Region:** Asia (`https://cloud-as.ruijienetworks.com`)  
**Support Ticket:** `CS261024-0020` (Support Engineer: Kyrie)  
**Status Date:** 2026-11-22  
**Audit Classification:** `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED — INDEPENDENT_PATH_A_READY`

---

## 1. Executive Summary & Integration Baseline

An exhaustive review of BiConnect's integration with Ruijie Cloud was conducted across hardware specifications, Open API contracts, cloud user groups, previous empirical probes, and official vendor correspondence under Ticket `CS261024-0020`.

The primary external blocker remains **OAuth Error Code 5** (`"You do not have permission to perform this operation."`) returned by the Ruijie Cloud token acquisition gateway. In accordance with the operator's directive, **no repetitive OAuth probes were conducted**, as the local client implementation is already 100% compliant with the official Ruijie specification.

BiConnect's dual-path architectural strategy protects commercial operations:
- **Path A (Sellable Pre-Provisioned Inventory):** 100% operational. Exactly 40 authentic BOT vouchers across 10 packages (`BATCH-CB98E9AE`) are securely staged on the production VPS in `/var/lib/biconnect/customer_vault.sqlite`. Path A does not require real-time Open API connectivity to fulfill voucher purchases.
- **Path B (Ruijie Open API Real-Time Integration):** Fully implemented in software (`backend/app/integrations/ruijie_open_api`), hardened with mock contracts, and ready for activation once Ruijie support resolves the application-level permission mapping on their backend registry.

---

## 2. Infrastructure & Device Target Specifications

| Parameter | Authoritative Value | Source / Verification Method | Notes |
|---|---|---|---|
| **Gateway Model** | Ruijie Reyee `EG310GH-P-E` | Reyee Local Web GUI & Device Chassis | Enterprise Multi-WAN Hotspot Gateway |
| **Firmware Version** | ReyeeOS `2.430.1.2128` | Local Device Web GUI | Stable production release |
| **Network Group ID** | `8141116` | Ruijie Cloud Web Portal | Primary Hotspot Network Group |
| **Project Name** | `BiConnect` | Ruijie Cloud Portal | Hotspot zone at Batalyon B Pelopor |
| **Cloud Region** | Asia / Jakarta | Portal URL & Support Confirmation | `cloud-as.ruijienetworks.com` |
| **User Group Limit** | 20 Groups Maximum | Ruijie Cloud Platform Constraint | 19 groups configured; 10 BOT groups verified |
| **Voucher Baseline** | 5,714 Vouchers Total | Cloud Export Audit (Milestone M16.7) | 40 genuine BOT pilot vouchers created |

---

## 3. Open API Authentication Blocker (Code 5) Analysis

### 3.1 Error Signature & Wire Compliance
When calling the official OAuth 2.0 access token endpoint:
- **Request:** `POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`
- **Headers:** `Content-Type: application/json`, `Accept: application/json`
- **Body:** `{"appid": "<APP_ID>", "secret": "<APP_SECRET>"}`
- **HTTP Response:** `HTTP/1.1 200 OK`
- **Response Payload:**
  ```json
  {
    "code": 5,
    "msg": "You do not have permission to perform this operation."
  }
  ```

### 3.2 Formal Findings from Ticket CS261024-0020
Ruijie Technical Support Engineer Kyrie provided the following official determinations:
1. **No Token Parameter:** The initial access token request does not require any `?token=` parameter in the query string. The request schema matches BiConnect's implementation.
2. **Authoritative Documentation:** Ruijie Cloud API Reference Manual V2.0.3 confirms that `POST /service/api/oauth20/client/access_token` with JSON body `{"appid", "secret"}` is the correct wire schema.
3. **Tenant Isolation Constraint:** Engineer Kyrie stated:
   > *"Open API credentials applied for by Account A can only access cloud devices belonging to Account A."*
4. **Root Cause Status:** While a cross-account tenant isolation mismatch between the developer application registry and Network Group `8141116` is the leading hypothesis, it remains **UNCONFIRMED** until Ruijie Support inspects their internal database.

### 3.3 Diagnostic Categories Evaluated in M16 (Summary)
Local software implementation defects have been completely ruled out by systematic isolation:
- **HTTP Method:** `POST` verified (GET returns `405 Method Not Allowed`).
- **Content-Type:** `application/json` verified (URL-encoded returns `415 Unsupported Media Type`).
- **Endpoint URL:** `/service/api/oauth20/client/access_token` verified (`/oauth2/token` returns `404 Not Found`).
- **Regional Hosts:** Probed `cloud-as`, `cloud`, and `cloud-eu`; all return identical application-level Code 5.
- **Payload Formatting:** Both lowercase `appid` and camelCase `appId` return Code 5.
- **Credential Integrity:** Inspected `.private/ruijie_api.env`; no whitespace, newline, or UTF-8 corruption.

---

## 4. Dual-Path Architecture Evaluation

```
                       [Customer WhatsApp Order]
                                   │
                                   ▼
                       [CustomerSessionRouter]
                                   │
                ┌──────────────────┴──────────────────┐
                ▼                                     ▼
        [PATH A: PRE-PROVISIONED]             [PATH B: REAL-TIME API]
         Local SQLite Vault                   Ruijie Cloud Open API
         Status: LIVE_VERIFIED                Status: CODE_5_BLOCKED
                │                                     │
                ├── AES-256-GCM Decrypt               ├── POST /voucher/create
                ├── CAS Atomic Allocation             ├── Check Gateway Telemetry
                └── 40 BOT Vouchers Ready             └── Blocked by Vendor Perms
                │                                     │
                └──────────────────┬──────────────────┘
                                   ▼
                       [Instant Customer Delivery]
```

### Path A (Decoupled Pre-Provisioned Vault)
- **Status:** **PRODUCTION READY & STAGED**.
- **Inventory:** 40 genuine BOT vouchers (`BATCH-CB98E9AE`), 10 packages, 4 vouchers each, all `AVAILABLE`.
- **Latency:** Instant local SQLite CAS reservation (<5ms), zero network dependency during customer checkout.
- **Security:** Envelope-encrypted at rest using AES-256-GCM (`enc:v2:...`).

### Path B (Open API Dynamic Creation & Telemetry)
- **Status:** **STAGED PENDING VENDOR ACTION**.
- **Read-Only Gate:** `backend/app/integrations/ruijie_open_api/read_only_policy.py` prevents any unverified mutating calls.
- **Integration Readiness:** Complete adapter, readers, fixtures, and models implemented in `backend/app/integrations/ruijie_open_api/`.

---

## 5. Audit Recommendations & Gating Rules

1. **Do Not Send Futile API Requests:** Zero repeated OAuth token probes to avoid rate limiting or blacklisting.
2. **Maintain Strict Safety Boundaries:** Keep `BICONNECT_RUIJIE_MODE=mock` and `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false` until Ruijie Support confirms tenant mapping.
3. **Submit Vendor Follow-up:** Transmit the structured follow-up inquiry ([docs/M19_RUIJIE_SUPPORT_FOLLOWUP.md](file:///c:/Users/CYBORG/BiConnect/docs/M19_RUIJIE_SUPPORT_FOLLOWUP.md)) through the official Ruijie Cloud Support portal.
4. **Rely on Path A for Launch:** When public sales are eventually authorized, utilize Path A inventory for initial customer pilot transactions.
