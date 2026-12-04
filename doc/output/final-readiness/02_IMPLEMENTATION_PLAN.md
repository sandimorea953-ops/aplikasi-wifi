# 02. IMPLEMENTATION PLAN — BICONNECT AUTONOMOUS COMPLETION

**Date:** 2026-11-08  
**Architecture Lead:** BiConnect Engineering  
**Scope:** Strategy, execution phases, security milestones, and acceptance verification.

---

## 1. Architectural Strategy

The system is constructed on strict multi-tenant and multi-environment boundaries:
1. **Zero-Trust Input Processing:** Every inbound WhatsApp message and DOKU callback must pass HMAC cryptographic verification before reaching internal business logic.
2. **Immutable Package & Order Modeling:** Package prices (Rp6.000 to Rp200.000) are hardcoded in code and server snapshots; user input can never tamper with order amounts.
3. **Deterministic Separation of State:**
   - Order Confirmation (`WAITING_PAYMENT`, `WAITING_CONFIRMATION`) vs Payment Settlement (`PAID`, `FULFILLED`).
   - Sandbox Test Assets (`sandbox_test_vault.sqlite`) vs Production Vault (`customer_vault.sqlite`).
   - Mock Test Vouchers vs Production Ruijie AP Hotspot credentials.

---

## 2. Phase-by-Phase Execution Roadmap

```mermaid
flowchart TD
    A["Phase A: Codebase Audit & Baseline Verification"] --> B["Phase B: Restore WhatsApp Bot (P0)"]
    B --> C["Phase C: DOKU Payment Gateway Sandbox & Reconciliation"]
    C --> D["Phase D: Customer Conversational Journey (8 Services)"]
    D --> E["Phase E: Exactly-Once MOCK Voucher Fulfillment"]
    E --> F["Phase F: Ruijie Cloud Read-Only Boundary Audit"]
    F --> G["Phase G: Database Integrity & Forensic Snapshot"]
    G --> H["Phase H: OWASP Security Hardening"]
    H --> I["Phase I: Automated Regression Test Execution"]
    I --> J["Phase J: Operations Runbook & Operator Quick Start"]
```

### Phase A: Codebase Audit & Baseline Verification
- Perform full codebase traversal, syntax validation, and dependency resolution.
- Verify Python virtualenv (`backend/.venv`) and FastAPI entrypoints.
- Check database sizes and SQLite PRAGMAs.

### Phase B: Restore WhatsApp Bot (P0 Priority)
- Diagnose reason for WhatsApp bot silence:
  - Check local Uvicorn port 8792 listener.
  - Diagnose Cloudflare Quick Tunnel lifespan and DNS resolution.
  - Discover zombie cloudflared processes and kill unresolvable retries.
  - Spawn fresh, healthy Cloudflare Quick Tunnel.
  - Query API.CO.ID webhook registrations via authenticated REST API.
  - Identify domain mismatch between expired tunnel and registered webhook.
  - Prepare operator guide for registration update.

### Phase C: DOKU Payment Gateway Sandbox & Reconciliation
- Audit DOKU Checkout Non-SNAP request preparation and notification handlers.
- Implement `checkout_get_signature` for official DOKU GET methods.
- Build `DokuReconciliationService` to query `/orders/v1/status/{invoice}`.
- Reconcile invoice `INV-ORD-SBX-322546D3` (Rp11.000) authoritatively using live DOKU Sandbox API.
- Validate exact IDR nominal matching, invoice matching, and transaction `SUCCESS` status.
- Implement idempotency protection to prevent duplicate voucher creation on repeated callbacks.

### Phase D: WhatsApp Purchase Flow & Customer Services
- Verify all 8 core services:
  1. Beli Voucher WiFi
  2. Cek Kuota & Masa Aktif
  3. Kelola Perangkat
  4. Riwayat Pembelian
  5. Beli Lagi / Perpanjang
  6. Bantuan Admin
  7. Status Jaringan
  8. FAQ & Panduan
- Integrate active reconciliation trigger into "Cek Status" (`btn_check_payment`) button.

### Phase E: Voucher Fulfillment Hardening
- Implement deterministic MOCK voucher generation with UUID-based credentials.
- Ensure zero write calls to Ruijie Cloud AP.
- Add clear test/mock disclaimers on all customer responses in sandbox mode.

### Phase F: Ruijie Cloud Protection
- Audit `read_only_policy.py` and `require_authorization` gatekeeper.
- Verify write methods remain inaccessible in Sandbox/Pilot mode.

### Phase G: Database Integrity
- Execute `PRAGMA integrity_check` and `PRAGMA foreign_key_check` on all SQLite databases.
- Confirm production vault `.private/customer_vault.sqlite` is completely unchanged.

### Phase H: Automated Test Suite Execution
- Run all 55+ unit, integration, boundary, and regression tests.
- Verify 100% PASS with 0 failures and 0 errors.

### Phase I: Deployment & Handoff
- Generate 14 structured project completion artifacts in `doc/output/final-readiness/`.
- Provide exact, actionable instructions for operator live testing.
