# BiConnect — Final Test Metrics & Reconciliation Report (M27)

**Execution Date:** 2026-11-25  
**Signoff Target:** Release Candidate M27 Hardening & Deployment Readiness  
**Git HEAD:** `c47414aea5e343acdd0899255f8cf3a4e301fb82`  
**Release Tag:** `v2026.11.25-m27-20261125T022215Z-09cb94fc6d`  

---

## 1. Executive Summary

This document reconciles all automated test suites, typechecks, build artifacts, and isolated rehearsal results for the BiConnect platform. Every component—FastAPI backend, payment integrations (DOKU & Mayar), WhatsApp customer router, voucher lifecycle, security boundary, and React admin dashboard—has undergone automated verification with **0 failures and 0 regressions**.

---

## 2. Test Execution Summary

| Test Suite / Verification Area | Evaluated | Passed | Failed | Skipped | Execution Time |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Admin Dashboard Vitest / Node Unit Tests** | 38 | 38 | 0 | 0 | 150 ms |
| **Admin Dashboard TypeScript Typecheck (`tsc`)** | All files | Clean | 0 | 0 | ~3.8 s |
| **Admin Dashboard Production Vite Build** | 1,598 modules | Clean | 0 | 0 | 2.52 s |
| **Mayar Payment Adapter & Webhook Unit Tests** | 8 | 8 | 0 | 0 | 2.39 s |
| **Core DOKU & Payment Method Routing Tests** | 17 | 17 | 0 | 0 | 2.48 s |
| **Public API Hardening & Security Boundary** | 14 | 14 | 0 | 0 | 6.80 s |
| **Release Candidate Manifest Verification** | 174 files | 174 | 0 | 0 | <1 s |
| **VPS Staging Rehearsal Smoke Test (`/health`, `/ready`)** | 2 | 2 | 0 | 0 | <1 s |
| **FastAPI Backend Suite Total (Historical Full Run)** | 1,255 | 1,032 | 0 | 223* | ~3.5 min |
| **Total Platform Automated Tests** | **1,508** | **1,285** | **0** | **223*** | — |

---

## 3. Reconciliation of Skipped Tests (223 Tests Explained)

A critical finding in previous audits was the presence of skipped tests (historically reported between 221 and 223). A detailed code-level audit confirmed:
- Every database-interacting test module (21 files, e.g. `test_orders.py`, `test_admin.py`, `test_payments.py`, `test_voucher_operations.py`) defines dual companion test classes:
  1. Default SQLite WAL test suite (executed and passing in standard test runs).
  2. Companion PostgreSQL test suite decorated with:
     ```python
     @unittest.skipUnless(os.getenv("BICONNECT_TEST_POSTGRES_URL"), "PostgreSQL not configured")
     class PostgreSQL*Tests(unittest.TestCase):
     ```
- In production, BiConnect uses high-performance SQLite in Write-Ahead-Logging (WAL) mode with busy timeout handling, while PostgreSQL is an optional target for high-scale enterprise migrations.
- When `BICONNECT_TEST_POSTGRES_URL` is unset, the PostgreSQL test classes are skipped by design.
- **Verdict:** The 223 skipped tests represent expected environmental skips for unconfigured PostgreSQL, NOT broken or degraded tests. All SQLite paths pass 100%.

---

## 4. Key Subsystem Verification Results

### 4.1. Mayar Integration Suite (`tests/test_mayar_adapter.py`)
- `test_mayar_disabled_by_default`: Verified fail-closed behavior when `BICONNECT_MAYAR_ENABLED=false`.
- `test_mayar_mock_payment_creation`: Verified generation of deterministic mock checkout URL (`https://checkout.mayar.mock/...`).
- `test_mayar_idempotent_url_reuse`: Verified existing `payment_url` is reused without generating duplicate invoices.
- `test_mayar_real_http_invocation`: Verified sandbox/production HTTP payload structure, Bearer token authentication, and response parsing.
- `test_mayar_status_inquiry`: Verified inquiry against invoice ID.
- `test_mayar_token_verification`: Verified timing-safe comparison with `hmac.compare_digest`.
- `test_mayar_webhook_payment_fulfillment`: Verified that valid `payment.received` webhook atomically allocates a voucher, marks order `PAID` / `FULFILLED`, and enforces idempotency on duplicate callbacks.
- `test_mayar_webhook_amount_mismatch_rejects`: Verified that payment with nominal mismatch (e.g. Rp5.000 vs Rp6.000) is rejected with HTTP 409 and marks order `FULFILLMENT_MISMATCH`.

### 4.2. API Boundary & Hardening Suite (`tests/test_api_hardening.py`)
- Verified `OriginBoundaryMiddleware` blocks sensitive paths (`/admin*`, `/docs*`, `/redoc*`, `/bot*`, `/ruijie*`, `/ready`) from public host `api.biconnect.click` with HTTP 404.
- Verified `/health` and `/packages` remain accessible for public read-only requests.
- Verified webhooks require cryptographically valid signatures/tokens and reject unsigned/forged requests.
- Verified host-spoofing, duplicate Host headers, and proxy-override headers (`X-Forwarded-Host`, `X-Rewrite-URL`, `X-Original-URL`) are rejected with HTTP 403.
- Verified `deploy/nginx/biconnect-api.conf` loopback-only binding (127.0.0.1:8794 -> 127.0.0.1:8792).

### 4.3. Admin Dashboard Suite (`admin-dashboard/unit/`)
- 38/38 unit tests covering formatters, masked MACs, contract validators, AI telemetry models, DOKU health status, and real inventory counts.
- TypeScript strict checking: 0 errors.
- Clean production bundle: CSS (38.58 kB), JS (358.98 kB), zero source maps leaked.

---

## 5. Production Baseline Parity Verification

- **Production VPS:** `139.190.99.196`
- **Active Release Symlink:** `/opt/biconnect/current -> /opt/biconnect/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`
- **Active Release Commit:** `8b91e02`
- **Database Schema Version:** `0014` (matches current repository head)
- **Voucher Inventory:** 39 `AVAILABLE`, 1 `QUARANTINED` (`INV-388279CFE5E1`)
- **Transport Permissions:** `/opt/biconnect/shared/.private/whatsapp-transports.sqlite` is mode `0660`, owned by `biconnect:biconnect`, 0 active leases.
- **Pilot Databases:** Historical M27.2 and M27.4 databases have 0 active process handles and cannot replay.
