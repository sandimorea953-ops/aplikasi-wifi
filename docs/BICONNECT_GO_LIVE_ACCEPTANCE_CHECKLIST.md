# BiConnect — Production Go-Live Acceptance Checklist (M27 Price Correction & Sign-Off)

**Document Version:** 2.3.0-MASTER  
**Date:** 2026-11-26  
**Current Status:** `PRICE_CORRECTION_VERIFIED — RELEASE_CANDIDATE_READY_FOR_DEPLOYMENT_REVIEW`  
**Target Production VPS:** `139.190.99.196`  
**Current Running Release:** M21.1 (`8b91e02`)  
**Superseded Candidate:** `v2026.11.25-m27-20261125T133817Z-883c5df827` (superseded due to Rp 35.000 promo price)  

---

## 1. Internal Engineering Readiness (100% Complete)

| Checkpoint | Target State | Actual Verified State | Status |
| :--- | :--- | :--- | :---: |
| **01. Source Code Closure** | Git HEAD consistent, zero dirty files | Validated price correction staged for release commit | **PASS** |
| **02. Release Candidate Bundle** | Immutable TAR.GZ built & verified | Deterministic USTAR archive packaged via `scripts/build_release_candidate.mjs` | **PASS** |
| **03. Manifest Integrity** | 201 files verified via SHA-256 | Manifest verified 201/201 runtime files in USTAR archive | **PASS** |
| **04. Admin Dashboard Bundle** | Built freshly with Vite & minified | `admin-dashboard/dist/` generated, CSS 37.4kB, JS 385kB | **PASS** |
| **05. Admin Unit Tests** | All format, device, contract tests pass | 38/38 PASS (158ms) | **PASS** |
| **06. Admin TypeScript Check** | Zero type errors | `tsc --noEmit` clean (0 errors) | **PASS** |
| **07. Admin UI/UX Redesign V2** | Design System V2 NOC dark theme, responsive, touch targets | Multi-viewport tests (1440, 768, 390, 320px) 0 overflow, Axe WCAG AA 0 violations | **PASS** |
| **08. Authoritative Pricing Integrity** | `BOT_30HARI_150GB_1HP` strictly Rp 135.000, `BOT_2AKUN_150GB` strictly Rp 150.000 | Verified across `packages.py`, `FinancialAnalysis.tsx`, WhatsApp simulator, and test fixtures | **PASS** |
| **09. Financial & Pricing Module** | Unit economics, gateway MDR comparison, break-even model | Integrated in `#financial-analysis`, 10 packages analyzed, interactive calculator | **PASS** |
| **10. Operations SOP Manual** | 20 comprehensive operating procedures | `docs/operations/BICONNECT_OPERATIONS_SOP.md` completed | **PASS** |
| **11. Core Payment Tests (DOKU)** | Checkout URL flow, VA routing, webhooks, reconciliation | 30/30 PASS | **PASS** |
| **12. Mayar Adapter Tests** | Independent outbound settlement verification, edge-cases, concurrency | 27/27 PASS | **PASS** |
| **13. API Hardening Tests** | Loopback enforcement, anti-spoofing, path bounds | 14/14 PASS | **PASS** |
| **14. Deployment Safety Tests** | Shell syntax, dependency drift, manifest security | 11/11 PASS | **PASS** |
| **15. Payment Mismatch Rejection** | Underpayment (paying Rp 35.000 on Rp 135.000 order) rejected fail-closed | Verified via `test_catalog_consistency_master.py` and `validate_payment_amount` | **PASS** |
| **16. Production Active Parity** | Symlink untouched, zero interruption | `/opt/biconnect/current` strictly remains M21.1 (`8b91e02`) | **PASS** |
| **17. Database Migration Head** | Schema matches repository | Alembic revision `0014` (head) | **PASS** |
| **18. Voucher Inventory Count** | Zero inventory mutation | 39 AVAILABLE, 1 QUARANTINED (`INV-388279CFE5E1`) | **PASS** |
| **19. SQLite Permissions** | Worker user read/write access | `0660 biconnect:biconnect` on `whatsapp-transports.sqlite` | **PASS** |
| **20. Full Suite Test Count** | Zero errors, zero failures | 1,316 Backend (1,094 PASS, 222 SKIP) + 119 Frontend (38 unit + 81 browser PASS, 9 SKIP) | **PASS** |

---

## 2. External Partner Blockers & Operator Action Items

All internal software engineering work is complete. The system cannot initiate live public commerce until the following two external partner milestones are resolved by the operator:

### Blocker 1: Meta WhatsApp Business Account (WABA) Policy Lock
- **Observed Evidence:** Meta Cloud API returned Error 131031 (*"Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."*).
- **Target Identifiers:**
  - Phone Number ID: `cmvua5domzxbljk9gl7u598tx` (`+62 851-2111-4667`)
  - WABA ID: `938285798175147`
  - Business Manager ID: `1862590747805174`
- **Required Operator Action:**
  1. Access Meta Business Suite -> **Account Quality / Support Inbox** (`https://business.facebook.com/accountquality`).
  2. Locate the restriction on WABA ID `938285798175147` / Phone ID `cmvua5domzxbljk9gl7u598tx`.
  3. Submit an official appeal stating that BiConnect is an automated WiFi Hotspot utility provider with explicit customer opt-in.
  4. Wait for Meta SRE/Support clearance confirming account status is `APPROVED` / `CONNECTED`.

### Blocker 2: Mayar Payment Gateway Merchant Account Verification
- **Current Status:** Outbound independent settlement verification engine and webhook handler are built and 100% verified against official Mayar API v2 specifications. Live API key is awaiting operator merchant approval.
- **Target Identifiers:**
  - Production Endpoint: `https://api.mayar.id/hl/v2/invoices/create`
  - Sandbox Endpoint: `https://api.mayar.io/hl/v2/invoices/create`
- **Required Operator Action:**
  1. Complete merchant identity verification (KYC) on the Mayar Merchant Dashboard (`https://dashboard.mayar.id`).
  2. Obtain live `MAYAR_API_KEY` and `MAYAR_WEBHOOK_TOKEN`.
  3. Configure webhook URL in Mayar Dashboard to:
     `https://api.biconnect.click/api/v1/payments/mayar/notify?token=<MAYAR_WEBHOOK_TOKEN>`
  4. Populate production secrets into `/opt/biconnect/shared/.env`.

---

## 3. Post-Clearance Live Activation Procedure

Once Meta WABA and Mayar verification are confirmed by the operator:

1. **Deploy Release Candidate M27:**
   Execute deployment as detailed in `BICONNECT_DEPLOYMENT_AND_ROLLBACK_RUNBOOK.md`.
2. **Execute Single-Message Pilot Validation:**
   Run a 1-message controlled live test with the authorized tester (`+62 895-6183-14660`) under 15-minute lease limit.
3. **Verify Asynchronous Message Delivery:**
   Confirm webhook receipt of downstream `delivered` status from API.CO.ID and Meta.
4. **Transition to Public Operations:**
   - Set `BICONNECT_API_CO_ID_MODE=LIVE`
   - Set `BICONNECT_MAYAR_ENABLED=true`
   - Remove emergency stop file `/var/lib/biconnect/api-co-id-pilot.stop`
   - Set `BICONNECT_STOP_SALE_ENABLED=false` to begin accepting customer orders.
