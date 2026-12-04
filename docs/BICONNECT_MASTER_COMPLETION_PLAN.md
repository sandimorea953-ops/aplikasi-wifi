# BiConnect — Autonomous Master Completion Plan

**Version:** 1.0.0  
**Directive:** Autonomous Full Project Completion  
**Target State:** `BICONNECT_PRODUCTION_MOCK_DEPLOYED — LIVE_ACTIVATION_PENDING`  
**Current Baseline:** Active VPS release `v2026.11.14-m15.2-20261114T120335Z-13851b8d53` (M15.2 MOCK), Artifact `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af`  
**Host Target:** `biconnectadmin@139.190.99.196`  

---

## 1. Architectural Strategy & Safety Boundaries

BiConnect is designed to run autonomously 24/7 on Ubuntu 24.04 VPS with zero dependency on the operator's laptop.
All development, testing, and deployments adhere to the non-negotiable safety boundaries:
1. `BICONNECT_STOP_SALE_ENABLED=true`
2. `BICONNECT_API_CO_ID_MODE=MOCK`
3. `BICONNECT_RUIJIE_MODE=mock`
4. `BICONNECT_DOKU_MODE=sandbox`
5. `BICONNECT_DOKU_PRODUCTION_ENABLED=false`
6. `BICONNECT_DOKU_CHECKOUT_ENABLED=false`
7. Meta webhooks disabled (`is_active: False`), emergency stop active (`/var/lib/biconnect/api-co-id-pilot.stop`).
8. Zero live voucher disconnections, zero real financial transactions, zero data loss.

External blockers (Meta WhatsApp Error 131031) do **NOT** stop project execution. All offline, mock, sandbox, admin, database, security, and release workflows continue autonomously.

---

## 2. Workstream Roadmap

```mermaid
flowchart TD
    WS1[WS1: M15.3 Release Reconciliation & VPS Deploy] --> WS2[WS2: Ruijie Cloud Integration & Voucher Lifecycle]
    WS2 --> WS3[WS3: Smart FUP Integration & Quota Notifications]
    WS3 --> WS4[WS4: Payment Gateway Sandbox & QRIS Engine]
    WS4 --> WS5[WS5: End-to-End Business Automation & Worker Safety]
    WS5 --> WS6[WS6: WhatsApp Customer Journeys & 8-Menu Workflows]
    WS6 --> WS7[WS7: Admin Dashboard Polish, Reporting & UI/UX]
    WS7 --> WS8[WS8: API, DB & Architecture Quality]
    WS8 --> WS9[WS9: Comprehensive Security Hardening & Zero-Secrets]
    WS9 --> WS10[WS10: Observability, Metrics & Worker Reliability]
    WS10 --> WS11[WS11: Backup Drills & 24/7 Independence Proof]
    WS11 --> WS12[WS12: Full Automated Testing Matrix]
    WS12 --> WS13[WS13: Final Verified Release Artifact & Deploy]
    WS13 --> WS14[WS14: External Blocker Register Management]
    WS14 --> WS15[WS15: Production Readiness Acceptance & Final Handover]
```

---

## 3. Detailed Workstream Execution Specifications

### WS01 — M15.3 Release Reconciliation & Deployment
- Reconcile previous manifest verification failure (PowerShell string evaluation vs python script execution).
- Create consistent database and environment backup on VPS.
- Deploy M15.3 artifact `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af` safely to `/opt/biconnect/releases/`.
- Validate post-deploy health, worker heartbeat, SQLite integrity, and Nginx.

### WS02 — Full Ruijie Cloud Integration
- Inspect `backend/app/integrations/ruijie_open_api/`.
- Audit OAuth Error 5, read-only client, and token cache.
- Implement formal domain states: `AVAILABLE`, `RESERVED`, `ISSUING`, `ISSUED`, `ACTIVE`, `EXHAUSTED`, `FUP_ACTIVE`, `EXPIRED`, `REVOKED`, `FAILED`, `UNKNOWN`.
- Implement idempotent voucher reservation, collision-free generation (6 chars `[a-z0-9]`), stock monitor, and device management (masked MAC unbind).

### WS03 — Smart FUP Integration
- Implement normalized FUP inspection service: `NORMAL`, `FUP_ACTIVE`, `QUOTA_EXHAUSTED`, `EXPIRED`, `UNKNOWN`.
- Real quota tracking (main quota, consumed quota, additional quota, remaining validity).
- Reminder generation engine for expiring vouchers and exhausted quotas.

### WS04 — Payment Gateway Integration
- Validate DOKU sandbox & Midtrans adapters.
- Exact raw-body signature verification (HMAC-SHA256) and replay protection.
- QRIS generation, status polling, callback idempotency, expiry handling, and operator reconciliation tools.

### WS05 — End-to-End Business Automation
- Order state machine (`DRAFT` -> `PENDING_PAYMENT` -> `PAYMENT_CONFIRMED` -> `ISSUING` -> `VOUCHER_ISSUED` -> `COMPLETED`).
- Transactional guarantees: 1 payment = 1 voucher, non-blocking asynchronous fulfillment.
- Failure recovery: safe voucher retrieval on delivery failure without duplicate issuance.

### WS06 — Complete WhatsApp Experience
- Canonical 8 menus:
  1. Beli Voucher WiFi
  2. Cek Kuota & Masa Aktif
  3. Kelola Perangkat
  4. Riwayat Pembelian
  5. Beli Ulang
  6. Bantuan Admin
  7. Informasi Jaringan
  8. FAQ
- Indonesian greetings (`halo`, `hai`, `p`, `ping`, `tes`, etc.) and graceful fallbacks.
- Status model: `ACCEPTED` -> `SENT` -> `DELIVERED` -> `READ` / `FAILED` / `UNKNOWN`.

### WS07 — Admin Dashboard Completion
- Review `admin-dashboard` React/Vite app.
- Ensure dedicated views: Orders, Payments, Vouchers, Customers, Network, Integration Health, Operational Controls, Reports.
- Professional UI/UX, responsive layout, dark/light theme integrity, accessible tables, CSV exports.

### WS08 — API, Database & Architecture Quality
- SQLite WAL mode, `busy_timeout=15000`, transaction boundaries.
- Schema migration audit (idempotency, backward compatibility).
- Standardized OpenAPI schemas, filtering, pagination, and unified error responses.

### WS09 — Comprehensive Security Hardening
- Zero plaintext credentials in code, bundles, or logs.
- Webhook signature authentication and request body size caps.
- Injection defense (SQL parameterization, XSS escaping, CSRF tokens).
- Secret rotation playbook for historical exposed API key.

### WS10 — Reliability, Observability & Performance
- Worker heartbeats (`outbox_worker`), circuit breakers, exponential backoff.
- System metrics: webhook latency, queue depth, DB lock duration.
- Performance profiling and caching strategy.

### WS11 — Backup, Disaster Recovery & 24/7 VPS Independence
- Scheduled SQLite backup with gzip and SHA-256 validation.
- Non-destructive restore drill verification.
- Verification of autonomous operation without operator laptop.

### WS12 — Full Automated Testing
- Unit tests, SQLite/PostgreSQL integration tests, end-to-end acceptance tests.
- Adversarial tests: poison messages, duplicate callbacks, tamper attacks, race conditions.
- Frontend test coverage.

### WS13 — Safe Continuous Release Engineering
- Final release artifact packaging, SHA-256 verification, atomic deployment.

### WS14 — External Blocker Management
- Ongoing tracking of Meta WABA Error 131031, Ruijie OAuth, and live merchant approval.

### WS15 — Final Production Acceptance
- Comprehensive Production Readiness Matrix sign-off and consolidated live activation playbook.
