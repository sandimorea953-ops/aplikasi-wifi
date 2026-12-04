# BICONNECT — GO-LIVE MASTER PLAN (M1 - M9)

**Document ID:** BICONNECT-DOC-GO-LIVE-001  
**Generated At:** 2026-11-09T01:53:30Z  
**Current Engineering Phase:** Milestone M7 / M8 Transition  
**System Status:** `RELEASE_CANDIDATE_INTERNALLY_VERIFIED — EXTERNAL_APPROVAL_PENDING`  

---

## 1. MILESTONE SUMMARY MATRIX

| Milestone | Description | Internal Status | Operational Status | Blocker / Dependency |
|:---|:---|:---:|:---:|:---|
| **M1: Baseline Stabilization** | Full regression suite (992 tests), zero DB mutation, secret scanning | **VERIFIED** | COMPLETED | None |
| **M2: Real Voucher Readiness** | Path A (Encrypted batch inventory) vs Path B (Ruijie Code 5 fail-closed) | **VERIFIED** | READY (Path A) | Ruijie Ticket CS261024-0020 (Path B only) |
| **M3: Production Infra** | `api.biconnect.id`, Cloudflare Named Tunnel, systemd/PM2, backup SOP | **VERIFIED** | IMPLEMENTED | Operator server DNS/tunnel setup |
| **M4: WhatsApp Live Readiness** | API.CO.ID integration, 12 customer conversation flows, admin whitelist | **VERIFIED** | READY | Production WhatsApp pairing |
| **M5: DOKU Production** | DOKU Checkout, SNAP VA, HMAC webhook, refund audit ledger | **VERIFIED** | SANDBOX READY | Production DOKU merchant approval |
| **M6: Admin Dashboard** | Vue 3 SPA, inventory separation (CLOUD/SELLABLE/MOCK), RBAC | **VERIFIED** | READY | Production build deployment |
| **M7: Pre-Production Acceptance**| 12 Deterministic E2E Scenarios (A - L) passing 100% | **VERIFIED** | COMPLETED | None |
| **M8: Controlled Pilot** | 100-voucher limit, stop-sale switch, 1-voucher operator test | **READY** | PENDING APPROVAL| Operator sign-off to start pilot |
| **M9: General Availability** | Public launch, 24/7 monitoring, automated backup rotation | **READY** | PENDING PILOT | Successful pilot completion |

---

## 2. DETAILED MILESTONE SPECIFICATIONS

### M1: Release Baseline Stabilization
- **Status:** `VERIFIED`
- **Scope:**
  - Full backend test suite execution: 992 evaluated, 772 executed, 772 passed, 0 failed, 220 skipped (PostgreSQL).
  - Database zero-mutation audit: `.private/customer_vault.sqlite` verified untouched (SHA256: `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`).
  - Secret scanning: Zero App IDs, secrets, bearer tokens, or plain voucher keys leaked in git or console logs.
- **Exit Gate:** 100% pass rate on all executed unit and integration tests.

### M2: Real Ruijie Voucher Readiness
- **Status:** `VERIFIED` (Path A Operational, Path B Blocked Externally)
- **Architecture Strategy:**
  - **Path A (Primary Go-Live Strategy):** Pre-provisioned vouchers created in Ruijie Cloud web portal by operator, exported as CSV, encrypted with AES-256-GCM, and ingested into local SQLite inventory store. Does not require active Ruijie Open API connection.
  - **Path B (Secondary Strategy):** Live Ruijie Cloud Open API integration. Currently blocked with vendor code 5 (`VENDOR_CODE_5_CAUSE_UNVERIFIED`). Client enforces read-only fail-closed behavior.
- **Stock Taxonomy:**
  - `SELLABLE`: Packaged with real unassigned encrypted vouchers.
  - `CATALOG_READY`: Catalog configured, sellable count is 0.
  - `PROFILE_NOT_AVAILABLE`: 140GB and 190GB multi-device packages (no Ruijie hardware profile).
- **Exit Gate:** Verified batch import CLI `import_pre_provisioned_vouchers.py` with duplicate rejection and cryptographic encryption.

### M3: Production Infrastructure & Network Topography
- **Status:** `VERIFIED` (Configuration files and scripts ready for deployment)
- **Topography:**
  - Production Domain: `api.biconnect.id`
  - Cloudflare Named Tunnel: Zero open inbound ports on host firewall; secure outbound TLS tunnel.
  - Process Supervisors: Linux systemd services (`biconnect-backend.service`, `biconnect-bot.service`) and PM2 for admin dashboard.
  - Automated Backup: Daily rotating encrypted SQLite snapshots with 30-day retention and SHA-256 verification.
- **Exit Gate:** Infrastructure runbook and configuration artifacts documented and verified.

### M4: WhatsApp Live Readiness
- **Status:** `VERIFIED` (Sandbox verified; production device pairing pending)
- **Flow Coverage:**
  - 12 comprehensive customer conversation flows:
    1. Greeting / Greeting with active session
    2. Interactive package menu display (8 canonical packages)
    3. Package selection and invoice generation
    4. Payment QRIS presentation with countdown timer
    5. Automatic voucher delivery upon payment webhook
    6. Voucher usage guidance & hotspot login instructions
    7. Voucher history check (`/status`, `/voucher`)
    8. Active session status and data usage reminder
    9. Device binding request (`/mac`)
    10. Help desk & operator human handoff (`/help`)
    11. Prompt injection & adversarial input sanitization (AI Policy Engine)
    12. Session cancellation & timeout handling
- **Security Guard:** Outbound messages sent during sandbox testing are strictly tagged `[MOCK - SANDBOX MODE]`.
- **Exit Gate:** API.CO.ID webhook receiver verified with signature verification.

### M5: DOKU Production Readiness
- **Status:** `VERIFIED` in Sandbox; Production Approval Pending
- **Security Specifications:**
  - HMAC-SHA256 signature verification for DOKU Checkout notifications.
  - SNAP VA asymmetric (RSA-SHA256) and symmetric (HMAC-SHA512) signature verification.
  - Strict price tampering prevention: order amount verified against backend database snapshot before accepting payment.
  - Idempotency guard: duplicate webhooks return HTTP 200 without duplicate voucher generation.
  - Refund Audit Ledger: requires minimum 8-char reference, non-dummy format, and minimum 12-char verified settlement proof data.
- **Exit Gate:** Sandbox end-to-end checkout, payment, and refund lifecycle verified.

### M6: Operational Admin Dashboard
- **Status:** `VERIFIED`
- **Dashboard Architecture:**
  - Vue 3 + Vite SPA with TypeScript and Pinia state management.
  - Unit tests: 29/29 passing; bundle size verified within 500kB gzip budget.
  - Tri-state inventory separation:
    - `CLOUD`: Real vouchers detected from Ruijie Cloud (or Path A local inventory).
    - `SELLABLE`: Verified unassigned vouchers ready for purchase.
    - `MOCK`: Sandbox simulation vouchers strictly isolated from production views.
  - Role-Based Access Control (RBAC): SuperAdmin, Finance, Operator roles with scoped permissions.
- **Exit Gate:** Clean production build (`pnpm run build`) with zero lint errors.

### M7: Pre-Production Acceptance Suite
- **Status:** `VERIFIED` & `COMPLETED`
- **Acceptance Scope:**
  - Deterministic execution of 12 real-world scenarios (A through L).
  - Out-of-stock handling with transition to `PAID_AWAITING_STOCK`.
  - Mutex locking under high-concurrency race conditions.
  - Phone-based data isolation with zero multi-tenant leakage.
- **Exit Gate:** All 12 scenarios passing with zero assertion failures.

### M8: Controlled Production Pilot
- **Status:** `READY` (Awaiting Operator Sign-Off)
- **Pilot Protocol:**
  - Step 1: Execute 1-voucher real payment test using operator's personal WhatsApp.
  - Step 2: Validate physical login on Ruijie EG310GH-P-E captive portal using the delivered voucher.
  - Step 3: Enable pilot mode with maximum 100-voucher safety cap.
  - Step 4: Verify emergency stop-sale kill switch (`BICONNECT_STOP_SALE_ENABLED=true`).
- **Exit Gate:** Operator sign-off after successful captive portal login and verified reconciliation.

### M9: General Availability (GA)
- **Status:** `PENDING PILOT COMPLETION`
- **Launch Actions:**
  - Remove pilot volume cap.
  - Transition monitoring to 24/7 continuous health checks.
  - Enable hourly financial reconciliation cron jobs.
  - Hand over operational documentation to network administrators.

---

## 3. GO-LIVE DECISION TREE & FLOW

```mermaid
flowchart TD
    M1["M1: Baseline Tests (PASS)"] --> M2["M2: Path A Voucher Import"]
    M2 --> M3["M3: Cloudflare Tunnel & Domain"]
    M3 --> M4["M4: WhatsApp Sender Pairing"]
    M4 --> M5["M5: DOKU Production Activation"]
    M5 --> M6["M6: Admin Dashboard Deploy"]
    M6 --> M7["M7: Acceptance Verification (PASS)"]
    M7 --> M8{"M8: Operator Pilot"}
    M8 -->|"1 Voucher Tested & Validated"| GA["M9: General Availability"]
    M8 -->|"Anomaly Detected"| Rollback["Execute Incident SOP & Stop-Sale"]
```
