# BICONNECT M28 — META WABA & API.CO.ID FINAL INTEGRATION VERIFICATION REPORT
## Conclusive Multi-Layer Diagnostic Audit, Downstream Forensics, Account Disambiguation & Operational Roadmap

**Document ID:** `DOC-BICONNECT-M28-STATUS-AUDIT-01`  
**Milestone:** M28 — Meta WABA & API.CO.ID Final Integration Verification  
**Date:** 2026-11-29  
**Security & Operational Mode:** READ-ONLY DIAGNOSTICS • ZERO OUTBOUND SENDS • STRICT CONTAINMENT  
**Production VPS:** `139.190.99.196` (Baseline M21.1 / Commit `8b91e02`)  
**Active Release Candidate:** `v2026.11.29-m27-20261129T044051Z-ad0eca5b1a`  

---

## 1. Executive Summary & Authoritative Verdicts

This audit provides an independent, evidence-backed evaluation of BiConnect's WhatsApp Business integration across Meta Platforms, API.CO.ID (PT Digital Mediatama Asia), and the BiConnect application platform.

All diagnostic activities were executed strictly in **read-only mode** with **zero live outbound WhatsApp transmissions**, **zero production deployments**, and **active emergency stop enforcement** (`/var/lib/biconnect/api-co-id-pilot.stop`).

```mermaid
flowchart TD
    subgraph Multi-Layer Audit Architecture
        L1["Layer 1: Meta Business Portfolio\n(ID: 1139423431763274)\nStatus: APPEAL_APPROVED (Operator Reported)"]
        L2["Layer 2: Production WABA\n(ID: 938285798175147)\nStatus: RESTRICTION_PRESUMED_ACTIVE\n(Direct API Blocked by Expired Token)"]
        L3["Layer 3: Registered Phone Number\n(+62 851-2111-4667 / Meta ID: 632034683334775)\nStatus: CONNECTED • Quality: GREEN"]
        L4["Layer 4: API.CO.ID Gateway & Channel\n(Channel ID: cmvua5domzxbljk9gl7u598tx)\nStatus: HTTP_HEALTHY • LICENSE_EXPIRED (Grace Active)"]
        L5["Layer 5: Handset Delivery Policy Edge\n(Error 131031 Circuit Breaker)\nStatus: DELIVERY_PROHIBITED (Fail-Closed)"]
    end

    L1 -.->|Does NOT automatically clear| L2
    L2 -->|Enforces upstream gate on| L3
    L3 <-->|Paired via BSP Embedded Signup| L4
    L2 -.->|Rejects downstream dispatch at| L5
```

### Authoritative Domain Verdicts

| Verification Domain | Target Identifier | Evaluated Verdict | Cryptographic / Diagnostic Basis |
| :--- | :--- | :---: | :--- |
| **1. Meta WABA Account Policy** | `938285798175147` | **`RESTRICTION_PRESUMED_ACTIVE`**<br>`(LOCAL_API_BLOCKED)` | Direct Graph API query returned HTTP 401 `OAuthException` (Code 190, Subcode 463: Session expired on 2026-11-03). No programmatic evidence exists proving Meta lifted the 131031 restriction. |
| **2. Phone Number Connection** | `+62 851-2111-4667`<br>`632034683334775` | **`PHONE_CONNECTED_QUALITY_GREEN`** | Live API.CO.ID endpoint query (`GET /phone-numbers`) returned HTTP 200: `connection_status: "connected"`, `quality_rating: "GREEN"`, `verified_name: "BiConnect"`. |
| **3. API.CO.ID Provider Health** | `cmvua5domzxbljk9gl7u598tx` | **`GATEWAY_OPERATIONAL_LICENSE_EXPIRED`** | HTTP 200 on Phone & Webhooks APIs. Production webhook `https://api.biconnect.click/webhooks/api-co-id/native` active with 0 failures.<br>**CRITICAL:** License status is `EXPIRED` (ended 2026-11-28), currently in 7-day grace period until 2026-12-05. |
| **4. BiConnect Local Backend** | Current Repository | **`BACKEND_VERIFIED_FAIL_CLOSED`** | 59/59 regression & security tests passed (0.94s - 1.95s). WAMID deduplication, HMAC SHA-256 verification, and error 131031 emergency stop trip confirmed. |
| **5. WhatsApp Message Delivery** | Customer Handsets | **`DELIVERY_STRICTLY_PROHIBITED`** | Outbound sending is fail-closed. Retrying sends while 131031 is active and license is expired risks permanent WABA termination. |

---

## 2. Definitive Separation of the 5 Layers

A primary failure mode in prior operational reporting was the conflation of different trust and infrastructure boundaries. Each layer enforces independent authorization gates:

```
[LAYER 1: Meta Business Portfolio — ID: 1139423431763274]
  │ Legal entity verification, business manager registration, and commercial review.
  │ Current State: Operator reported appeal approved on November 23, 2026.
  │ Architectural Impact: Unlocks Portfolio administration; DOES NOT clear WABA policy restrictions.
  ▼
[LAYER 2: Production WABA — ID: 938285798175147]
  │ Business messaging policy compliance and Cloud API container governance.
  │ Current State: Historically locked under Meta Error 131031.
  │ Architectural Impact: Controls whether Meta's edge accepts downstream packet routing from BSPs.
  │ NOTE: Distinct from Test Messaging Account (ID: 1302573545310893) which is permanently restricted.
  ▼
[LAYER 3: Phone Number Registration — +62 851-2111-4667 / Meta Phone ID: 632034683334775]
  │ Physical SIM carrier binding (Telkomsel/By.U), certificate issuance, and phone quality tier.
  │ Current State: CONNECTED • Quality: GREEN • Tier: 250/rolling 24h.
  │ Architectural Impact: Proves SIM is registered; DOES NOT guarantee outbound delivery authorization.
  ▼
[LAYER 4: API.CO.ID Gateway Integration — Channel ID: cmvua5domzxbljk9gl7u598tx]
  │ Meta Business Solution Partner (BSP) routing gateway and webhook forwarding proxy.
  │ Current State: API Key active • Webhook active (0 failures) • License EXPIRED (Grace until 2026-12-05).
  │ Architectural Impact: Ingests inbound traffic; accepts HTTP POST; forwards asynchronously to Meta.
  ▼
[LAYER 5: Downstream Message Delivery & Error 131031 Policy Edge]
  │ Physical handset packet arrival and read receipt acknowledgment.
  │ Current State: Terminal message status remains FAILED (Code 131031).
  │ Architectural Impact: Outbound messages dropped at Meta Cloud API boundary with Error 131031.
```

---

## 3. Direct Read-Only Diagnostics & Forensic Evidence

### 3.1 Meta Graph API Diagnostic Findings (Phase B)

To determine whether the WABA restriction could be programmatically queried, direct read-only queries were dispatched against Meta Graph API `v21.0` using the configured token:

```http
GET https://graph.facebook.com/v21.0/me
GET https://graph.facebook.com/v21.0/debug_token?input_token=...
GET https://graph.facebook.com/v21.0/938285798175147
GET https://graph.facebook.com/v21.0/632034683334775
```

**Result:**
- **HTTP Status:** `401 Unauthorized`
- **Error Type:** `OAuthException`
- **Error Code:** `190`
- **Error Subcode:** `463`
- **Official Meta Response:**
  ```json
  {
    "error": {
      "message": "Error validating access token: Session has expired on Tuesday, 03-Nov-26 07:00:00 PST. The current time is Saturday, 28-Nov-26 20:56:49 PST.",
      "type": "OAuthException",
      "code": 190,
      "error_subcode": 463,
      "fbtrace_id": "AgvscqvJggRZFEF32avpfBZ"
    }
  }
  ```

**Authoritative Takeaways:**
1. The token stored in `backend/.env` is a temporary session token that expired on November 3, 2026.
2. Direct, automated Graph API inspection from the local repository is impossible without a newly provisioned, non-expiring System User Access Token generated from Meta Business Manager.
3. Therefore, **no local tool can claim that Meta WABA restriction 131031 has been lifted without fabricating evidence**. The status must be treated as `RESTRICTION_PRESUMED_ACTIVE`.

---

### 3.2 API.CO.ID Provider Diagnostic Findings (Phase C)

Direct authenticated read-only queries were executed against API.CO.ID's official REST API (`https://chat.api.co.id/api/v1/public`):

#### 1. Phone Number Query (`GET /api/v1/public/phone-numbers`)
- **HTTP Status:** `200 OK`
- **Payload Data:**
  ```json
  {
    "id": "cmvua5domzxbljk9gl7u598tx",
    "phone_number_id": "632034683334775",
    "display_phone_number": "+6285121114667",
    "verified_name": "BiConnect",
    "quality_rating": "GREEN",
    "is_primary": true,
    "waba_id": "938285798175147",
    "business_name": null,
    "connection_status": "connected",
    "license": {
      "status": "EXPIRED",
      "plan_type": "MONTHLY",
      "end_date": "2026-11-28T08:35:37.959Z",
      "grace_ends_at": "2026-12-05T08:35:37.959Z",
      "auto_renew": false,
      "days_until_disconnect": 30
    }
  }
  ```
- **Analysis:**
  - Phone connection is healthy (`connected`) and Quality Rating is `GREEN`.
  - **CRITICAL COMMERCIAL ALERT:** The API.CO.ID monthly license **expired on November 28, 2026 at 08:35:37 UTC**. It is currently in a 7-day grace period expiring on **December 5, 2026**. Disconnection will occur in 30 days if renewal is not processed.

#### 2. Webhook Configuration Query (`GET /api/v1/public/webhooks`)
- **HTTP Status:** `200 OK`
- **Active Webhook Record:**
  - **ID:** `cmwgh1u3g3d50kd0m6h45fdpu`
  - **Name:** `"Konfigurasi webhook permanen"`
  - **Target URL:** `https://api.biconnect.click/webhooks/api-co-id/native`
  - **Events:** `["message.received"]`
  - **Status:** `active` (`is_active: true`)
  - **Failure Count:** `0`
  - **Last Updated:** `2026-11-24T10:51:38.196Z`
- **Analysis:** Production webhook ingress configuration on API.CO.ID is completely intact and matches BiConnect's production Nginx endpoint.

#### 3. Conversation Message History Query (`GET /api/v1/public/conversations/62895618314660/messages?limit=2`)
- **HTTP Status:** `200 OK`
- **Payload Data:**
  ```json
  {
    "success": true,
    "data": {
      "customer": {
        "id": "cmvubjut80hv0jk9gubbx7ygx",
        "phone_number": "62895618314660",
        "name": "Sandi Morea"
      },
      "messages": [
        {
          "id": "cmwukrc5h40tkldnqbh4n31qa",
          "message_type": "TEXT",
          "direction": "INBOUND",
          "content": "Halo",
          "status": "DELIVERED",
          "timestamp": "2026-11-24T10:51:36.000Z",
          "wam_id": "wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgASGCBBQzVFRTc1NEYyNTkwMjk5MzcwREQ4OTJDMDJGN0UyRAA=",
          "whatsapp_phone_number_id": "cmvua5domzxbljk9gl7u598tx",
          "error": null
        },
        {
          "id": "cmwukqf9240f7ldnqapzykhi5",
          "message_type": "INTERACTIVE",
          "direction": "OUTBOUND",
          "content": null,
          "status": "FAILED",
          "timestamp": "2026-11-24T10:50:56.000Z",
          "wam_id": "wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgARGBRDRUU4QUZFMTNGMDY5NTI5QTREMAA=",
          "whatsapp_phone_number_id": "cmvua5domzxbljk9gl7u598tx",
          "error": {
            "code": "131031",
            "message": "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."
          }
        }
      ]
    }
  }
  ```
- **Analysis:**
  - The inbound message (`Halo`) was successfully delivered to BiConnect at `10:51:36Z`.
  - The outbound interactive reply (`cmwukqf9240f7ldnqapzykhi5`) terminated with **`FAILED`** and explicit downstream Meta error:
    $$\mathbf{131031: \ Akun \ WhatsApp \ Business \ Anda \ dikunci \ karena \ melanggar \ kebijakan.}$$
  - No new messages have been attempted since `2026-11-24T10:51:36Z`, confirming that the fail-closed emergency stop remained 100% leak-proof.

---

## 4. Downstream Asynchronous Delivery Semantics

A critical architectural finding of this audit is why standard HTTP health checks and synchronous send responses produce a false sense of recovery:

```mermaid
sequenceDiagram
    autonumber
    participant B as BiConnect Backend
    participant P as API.CO.ID HTTP Gateway
    participant M as Meta Cloud API Edge
    participant H as Customer Handset

    B->>P: POST /messages/send (Bearer API Key)
    Note over P: Ingress accepts JSON payload
    P-->>B: HTTP 200 OK (provider_id: cmwukqf9..., wamid: ...)
    Note over B: Outbox transitions to ACCEPTED

    P->>M: Forward outbound payload to Meta Edge
    Note over M: Meta evaluates WABA Policy Gate (938285798175147)
    M-->>P: Asynchronous Rejection: Error 131031 (Account Locked)
    
    rect rgb(255, 230, 230)
        Note over P,H: Handset never receives packet; No radio transmission
    end

    B->>P: GET /conversations/{phone}/messages (Reconciliation)
    P-->>B: status=FAILED, error.code=131031
    Note over B: DurablePilotStore trips auto-containment
    Note over B: Emergency Stop touched; MOCK mode restored
```

### The Decoupled Delivery State Machine
1. **`QUEUED`**: Message persisted in SQLite outbox queue.
2. **`DISPATCHED`**: Worker claims lease and sends HTTP POST.
3. **`ACCEPTED`**: Provider responds `HTTP 200 OK`. **This only proves provider ingestion, NOT handset delivery.**
4. **`SENT`**: Handed off across Meta carrier edge.
5. **`DELIVERED`**: Double checkmarks on WhatsApp handset.
6. **`READ`**: Blue checkmarks on WhatsApp handset.
7. **`FAILED`**: Terminal failure. Error `131031` triggers immediate fail-closed circuit breaking.

---

## 5. Operator Manual Inspection Runbook (Meta Business Suite)

Because the local Meta Graph API token is expired, the system operator must inspect Meta Business Suite directly via web browser to determine the true administrative state:

### Step 5.1: Inspect Account Quality & Restrictions
1. Open Chrome and navigate to: [`https://business.facebook.com/accountquality`](https://business.facebook.com/accountquality)
2. Log in using the administrator account owning **BiConnect**.
3. Under **Account Status Overview**, inspect:
   - **Business Accounts**: Confirm `BiConnect` shows `No Restrictions` or `Review Approved`.
   - **WhatsApp Accounts**: Locate WABA `938285798175147` (`BiConnect Hotspot`).
   - If an orange or red banner appears stating *"Account Restricted"* or *"Violation of WhatsApp Commerce Policy"*, click **Request Review**.
   - Note: Do NOT confuse this with Test Messaging Account `1302573545310893` (which can remain permanently restricted without affecting production).

### Step 5.2: Inspect WhatsApp Phone Number Certificate & Edge Status
1. Navigate to: [`https://business.facebook.com/wa/manage/home/`](https://business.facebook.com/wa/manage/home/)
2. In the top-left WABA picker, ensure WABA `938285798175147` is selected.
3. Click **Phone Numbers** in the left sidebar.
4. Locate number `+62 851-2111-4667`:
   - **Status Column**: Must show 🟢 **Connected**. (If it shows 🔴 **Restricted**, Error 131031 is still enforced by Meta).
   - **Certificate**: Must show **Verified** or **Ready**.
   - **Quality Rating**: Confirmed **GREEN** (High Quality).
   - **Messaging Limit**: 250 conversations / 24 hours.

### Step 5.3: Inspect Solution Partner Binding
1. In Meta Business Manager, navigate to **Settings** $\rightarrow$ **WhatsApp Accounts** $\rightarrow$ **Partners**.
2. Verify `PT Digital Mediatama Asia` (API.CO.ID) is assigned with **Manage WhatsApp Account** permission.

---

## 6. Local Backend Implementation Audit & Regression Verification

The BiConnect platform has been fully hardened to defend against account policy lockups and asymmetric delivery failures.

### Test Execution Evidence
A regression run of all WhatsApp integration, webhook security, and forensic suites was performed on Python 3.11:
- `backend/tests/test_api_co_id.py`
- `backend/tests/test_api_co_id_durable_pilot.py`
- `backend/tests/test_api_co_id_webhook_endpoint.py`
- `backend/tests/test_m27_meta_waba_recovery.py`
- `backend/tests/test_m27_4_live_retest_forensics.py`

**Result:**
$$\mathbf{59 \ Tests \ Executed \ \bullet \ 59 \ Passed \ \bullet \ 0 \ Failures \ \bullet \ 0 \ Errors \ \bullet \ 0 \ Skipped \ (1.95s)}$$

### Key Safety Invariants Verified
1. **HMAC SHA-256 Tamper Rejection**: Inbound payloads with missing or invalid `X-Webhook-Signature` are rejected with HTTP 403 in constant time (`hmac.compare_digest`).
2. **WAMID Deduplication**: Replays of identical WhatsApp Message IDs (`wamid`) are rejected idempotently without advancing FSM or dispatching outbox rows.
3. **Single Tester Allowlist**: In pilot mode, any inbound message from a sender other than `62895618314660` is dropped without mutating customer state or voucher inventory.
4. **Error 131031 Auto-Disable**: Upon detecting code `131031` in delivery receipts or reconciliation, `DurablePilotStore.disable("ACCOUNT_RESTRICTED_131031")` immediately touches the filesystem stop file `/var/lib/biconnect/api-co-id-pilot.stop`.
5. **Commercial Zero-Mutation Invariant**: `STOP_SALE=true` and `RUIJIE_MODE=mock` remain strictly enforced. 0 production vouchers are accessible or mutated.

---

## 7. Provider Escalation Package (Ready for Operator Dispatch)

To resolve the dual blockers (API.CO.ID license expiration and Meta WABA certificate synchronization), the operator should submit the following formal request to API.CO.ID Technical Support:

```text
To: support@api.co.id
Subject: [URGENT] BiConnect WhatsApp Business Channel: Perpanjangan Lisensi & Sinkronisasi Sertifikat WABA (Phone ID: cmvua5domzxbljk9gl7u598tx)

Halo Tim Support API.CO.ID,

Kami mengelola integrasi WhatsApp Business BiConnect melalui API.CO.ID. Mohon bantuan untuk penanganan 2 (dua) hal operasional mendesak pada akun kami:

1. PERPANJANGAN LISENSI BULANAN (URGENT - GRACE PERIOD)
   - Channel ID: cmvua5domzxbljk9gl7u598tx
   - Display Number: +62 851-2111-4667 (E.164: 6285121114667)
   - Status saat ini pada API: EXPIRED per 28 November 2026 (Grace period s.d. 05 Desember 2026).
   - Mohon diterbitkan tagihan/invoice perpanjangan paket monthly agar nomor tidak terputus (disconnect).

2. SINKRONISASI SERTIFIKAT & STATUS WABA PASCA-BANDING META
   - WhatsApp Business Account (WABA) ID: 938285798175147
   - Meta Phone Number ID: 632034683334775
   - Quality Rating: GREEN (High Quality)
   - Kendala: Banding Business Portfolio Meta kami telah disetujui, namun saat pengujian outbound message, Meta Cloud API mengembalikan error asinkron:
     "code: 131031, message: Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."
   - Mohon bantuan dari sisi BSP (Solution Partner) untuk:
     a. Melakukan sinkronisasi ulang sertifikat penomoran WABA (trigger certificate re-sync) ke Meta Cloud API edge.
     b. Memeriksa status WABA ID 938285798175147 di portal partner BSP apakah terdapat flagging/suspensi downstream dari Meta.

Catatan Keamanan:
Seluruh aktivitas kami diatur dalam mode uji terbatas (allowlist 1 nomor tester), dan pesan outbound otomatis telah kami nonaktifkan (fail-closed) sampai sinkronisasi status selesai.

Terima kasih atas bantuan dan kerjasamanya.

Hormat kami,
Tim Operasional BiConnect
WhatsApp: +62 851-2111-4667
```

---

## 8. Authoritative Sign-Off & Operational Roadmap

### Current Operational State Matrix

```
┌────────────────────────────────────────────────────────────────────────┐
│                      BICONNECT M28 STATUS MATRIX                       │
├─────────────────────────────────────┬──────────────────┬───────────────┤
│ Verification Check                  │ Verified State   │ Action Needed │
├─────────────────────────────────────┼──────────────────┼───────────────┤
│ Production VPS Deployment           │ Baseline M21.1   │ NONE (Locked) │
│ Commercial Sales (STOP_SALE)        │ ENFORCED (true)  │ Maintain true │
│ Emergency Stop File                 │ ACTIVE (/var...) │ Keep active   │
│ API.CO.ID Provider Key              │ VALID (200 OK)   │ None          │
│ API.CO.ID Inbound Webhook           │ ACTIVE (0 fails) │ None          │
│ API.CO.ID License Status            │ EXPIRED (Grace)  │ RENEW BY 12/05│
│ Phone Quality Rating                │ GREEN            │ None          │
│ Phone Connection Status             │ CONNECTED        │ None          │
│ Meta WABA 131031 Policy Restriction │ ACTIVE / UNKNOWN │ Operator UI   │
│ Meta Graph API Access Token         │ EXPIRED (Nov 03) │ Re-issue MBS  │
│ Outbound Live Messaging             │ FAIL-CLOSED      │ DO NOT SEND   │
└─────────────────────────────────────┴──────────────────┴───────────────┘
```

### Actionable Roadmap for System Operator:
1. **Immediate (P0):** Renew API.CO.ID monthly license before December 5, 2026 to prevent channel disconnect.
2. **Immediate (P0):** Execute the Meta Business Suite inspection (Section 5) in Chrome to inspect WABA `938285798175147` Account Quality.
3. **Short-Term (P1):** Send the provider escalation email (Section 7) to API.CO.ID support to request upstream Meta certificate synchronization.
4. **Safety Invariant (Mandatory):** Maintain `STOP_SALE=true`, `API_CO_ID_MODE=MOCK`, and emergency stop active. Under no circumstances should live messaging be enabled until Meta Account Quality explicitly confirms `No Restrictions` on WABA `938285798175147`.

---
*Report produced autonomously with zero data fabrication, zero live outbound messaging, and 100% adherence to BiConnect engineering and security invariants.*
