# BiConnect — Security & Operational Reliability Audit

**Document Version:** 2.0.0  
**Audit Baseline Date:** 2026-11-25  
**Auditor Roles:** Senior Security Engineer, Backend Reliability Engineer, SRE  
**Subject Systems:** FastAPI Backend (`backend/app/`), SQLite Vault, Admin Dashboard (`admin-dashboard/`), Payment Gateways (DOKU & Mayar), WhatsApp Transports  
**Audit Scope:** Controls verification through Milestone M27.4 + Payment Settlement Security Gate  
**Operational Status:** Security Gate Verified (`PAYMENT_SETTLEMENT_SECURITY_VERIFIED`), Production Baseline M21.1 untouched  

---

## 1. Executive Summary

This audit assesses the defensive posture, operational reliability, and cryptographic controls of the BiConnect platform. BiConnect enforces a **defense-in-depth, fail-closed security architecture**. Key verified safeguards include:
1. Complete decoupling of inbound webhook authentication from independent outbound financial settlement verification.
2. Complete absence of plaintext voucher passwords or external API secrets in database projections and frontend payloads.
3. Hardware-backed AES-256-GCM encryption at rest for the production voucher vault (`customer_vault.sqlite`).
4. Strict cross-gateway isolation preventing transaction replay between DOKU and Mayar.
5. Strict local credential hygiene: admin authentication credentials are held only in memory and never stored in `localStorage`, `sessionStorage`, or cookies.

---

## 2. Comprehensive Security Control Evaluation

### 2.1 Admin Authentication & Session Management
- **Mechanism:** HTTP Basic Authentication (`Authorization: Basic <base64>`) over HTTPS.
- **Frontend Hygiene:**
  - Verified by test `login dibutuhkan dan kredensial tidak dipersistenkan`: `localStorage.length + sessionStorage.length == 0`.
  - Credentials remain strictly in-memory within closure scope (`lib/api.ts`).
  - Closing the browser tab or issuing a reload immediately invalidates the administrative session.
  - 401 Unauthorized responses trigger automatic credential clearance and dispatch an `admin-unauthorized` event to redirect to the login screen.
- **Access Level:** Role is strictly locked to `administrator` with `read_only: true`. Production mutations are physically uncallable from the dashboard.

### 2.2 Payment Settlement Verification Gate (M27 Architecture)
- **Problem Addressed:** Webhook forging, fake payment callbacks, and network manipulation.
- **Two-Step Verification Architecture:**
  1. *Step 1 (Inbound Webhook Verification):* Webhook payload token verified via timing-safe HMAC SHA-256 (`hmac.compare_digest`).
  2. *Step 2 (Authoritative Outbound Settlement Inquiry):* The webhook is treated solely as an event notification signal. Before the backend transitions an order to `PAID` or allocates any voucher from inventory, the backend initiates an independent outbound HTTPS query using server credentials to the official Mayar API:
     `GET /hl/v2/invoices/{id}` or `GET /hl/v2/transactions/{id}`
  3. *Validation Criteria:*
     - Exact status match (`data.status == "paid"`).
     - Exact IDR gross amount match (`data.amount == expected_amount`).
     - Exact currency match (`data.currency == "IDR"`).
     - Merchant/user ID match (`data.userId == configured_merchant_id`).
  4. *Fail-Closed Policy:* If the outbound inquiry times out, returns HTTP 5xx, or experiences connection loss, the order transitions to `SETTLEMENT_VERIFICATION_PENDING` with HTTP 503. **Zero vouchers are issued, zero inventory is decremented, and zero revenue leakage occurs.**

### 2.3 Cross-Gateway Isolation (Mayar vs. DOKU)
- DOKU checkout and SNAP VA routers actively verify order payment method:
  - If a DOKU notification references an order created for Mayar, it is rejected with **HTTP 409 Conflict**.
  - If a Mayar webhook references an order created for DOKU, it is rejected with **HTTP 409 Conflict**.
- Verified by automated tests in `test_mayar_adapter.py` and `test_doku_reconciliation.py`.

### 2.4 Cryptographic Storage of Real Inventory (AES-256-GCM)
- Real voucher passwords generated from Ruijie Cloud are encrypted using AES-256-GCM before writing to `real_voucher_inventory` in `customer_vault.sqlite`.
- Master encryption key (`BICONNECT_VAULT_KEY`) is stored outside the web root in `/etc/biconnect/` with 0600 permissions, owned by user `biconnect:biconnect`.
- At rest, voucher credentials cannot be extracted via raw SQLite queries.
- Current Production Vault State: Exactly 39 `AVAILABLE` vouchers, 1 `QUARANTINED` voucher (`INV-388279CFE5E1`), 0 active leases.

### 2.5 Secret Redaction & Privacy-Preserving Identifiers
- **Customer Phone Numbers:** Masked in logs and simulator UI (`62895***4660`).
- **Device MAC Addresses:** Masked across all API projections (`02:00:***:12:34`). Full unmasked MAC addresses are never exposed to the admin UI.
- **Voucher Codes:** Masked as `VOUC-****-1234` in administrative audit screens. Plaintext codes are delivered only once to the verified customer via WhatsApp upon successful settlement.
- **Secret Rejection Contract:** Automated tests in `test_contracts.ts` and `admin.spec.ts` actively assert that API projections containing `access_token`, `client_secret`, or raw credentials fail validation rather than rendering.

### 2.6 Outbox Durability & Worker Lease Isolation
- **Durable Notification Outbox:** Message delivery jobs are enqueued to a durable SQLite outbox table (`notification_outbox`). Messages survive process restarts.
- **Worker Leases:** Sender leases in `whatsapp-transports.sqlite` use SQLite transactions with atomic lease acquisition (`lease_expires_at > now()`).
- **Permission Hardening (M27.3):** Verified permissions `0660` with group `biconnect` on `/opt/biconnect/shared/.private/whatsapp-transports.sqlite`.

### 2.7 Emergency Stop & Containment Flags
- **Master Emergency Stop:** File-based trigger `/var/lib/biconnect/api-co-id-pilot.stop`. When present, all outbound WhatsApp transmissions and pilot loops abort instantly.
- **Commercial Stop-Sale:** `BICONNECT_STOP_SALE_ENABLED=true` in `/etc/biconnect/biconnect.env`. Blocks all customer checkout requests.
- **Mock Transports:** `API_CO_ID_MODE=MOCK`, `DOKU_MODE=sandbox`, `RUIJIE_MODE=mock`.

---

## 3. Threat Modeling & Attack Surface Review

| Attack Vector | Vulnerability Assessment | Implemented Mitigation | Residual Risk |
| :--- | :--- | :--- | :---: |
| **Inbound Webhook Forgery** | Attacker posts fake `{ "status": "paid" }` to `/api/mayar/webhook` | Outbound settlement inquiry verifies invoice state directly with Mayar API using server key. Fake payloads ignored with HTTP 403 or 409. | **NEGLIGIBLE** |
| **Replay Attack on Payment** | Attacker re-sends valid historical webhook callback | Idempotent transaction ledger (`customer_orders` status checked; duplicate callbacks return HTTP 200 without duplicate voucher allocation). | **NEGLIGIBLE** |
| **Admin Credential Sniffing** | Attacker inspects local browser storage | Zero credentials stored in localStorage/sessionStorage. In-memory Basic Auth headers discarded upon tab close. | **NEGLIGIBLE** |
| **MAC Address Spoofing (Free Wi-Fi)** | Customer spoofs MAC address of an active user | Ruijie portal verifies voucher credentials against active user group. Unbind requests require admin review and operator capability key. | **LOW** |
| **Stale Outbox Message Replay** | Old failed outbound row 1 replays when system restarts | Isolated pilot database strategy (`api-co-id-pilot-m27-4.sqlite`). Historical rows quarantined. | **NEGLIGIBLE** |
| **SQL Injection in Admin Search** | Attacker passes SQL syntax in search box `?q=` | All SQLAlchemy queries utilize parameterized bindings (`select().where(...)`). No raw string interpolation. | **NEGLIGIBLE** |

---

## 4. Operational Recommendations

1. **Keep Emergency Stop Armed:** Retain `/var/lib/biconnect/api-co-id-pilot.stop` active until Meta WABA account error 131031 is formally resolved.
2. **Key Rotation Schedule:** Upon transition to production, rotate `BICONNECT_VAULT_KEY` and regenerate `MAYAR_WEBHOOK_TOKEN` using the automated rotation runbook (`docs/M18_API_CO_ID_CREDENTIAL_ROTATION_RUNBOOK.md`).
3. **Database Backup Validation:** Verify daily SQLite automated snapshots of `/var/lib/biconnect/customer_vault.sqlite` using SQLite `.backup` API to prevent corrupt reads during concurrent worker transactions.
