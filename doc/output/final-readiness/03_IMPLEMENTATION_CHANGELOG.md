# 03. IMPLEMENTATION CHANGELOG — BICONNECT

**Date:** 2026-11-08  
**Scope:** Chronological record of architectural fixes, security patches, and functional improvements.

---

## Change 1: Inbound Webhook Parameter Hardening
- **File:** `backend/app/api/api_co_id_webhook.py`
- **Component:** `get_or_create_router()`
- **Type:** Security Bugfix (P0)
- **Description:** Forcibly set `allow_simulated_payment=False` on all inbound customer WhatsApp sessions created from webhooks. Prevents any external WhatsApp message from inheriting simulated payment capabilities.
- **Diff:**
  ```python
  def get_or_create_router(
      recipient_e164: str,
      max_outbound: int = 60,
      unlimited: bool = False,
  +   allow_simulated_payment: bool = False,
  ) -> CustomerSessionRouter:
  ```

---

## Change 2: Decoupling "Konfirmasi" Button from Simulated Fulfillment
- **File:** `backend/app/services/customer_router.py`
- **Component:** `CustomerSessionRouter.process_input()` (PURCHASE & WAITING_PAYMENT states)
- **Type:** Security Bugfix (P0)
- **Description:**
  - Removed `btn_confirm_pay` from the simulated payment conditional block.
  - Tapping "Konfirmasi" (`btn_confirm_pay`) now creates a payment request via `CheckoutPaymentAdapter.create_payment()` and transitions the order strictly to `OrderStatus.WAITING_PAYMENT` with `PaymentStatus.WAITING_CONFIRMATION`.
  - Zero vouchers are issued upon tapping "Konfirmasi".
  - Simulation is restricted exclusively to internal unit tests where `allow_simulated_payment=True` and `sel == "btn_simulate_pay"`.

---

## Change 3: Dynamic Order ID Prefix Based on Environment
- **File:** `backend/app/services/customer_router.py`
- **Component:** `CustomerSessionRouter.stage_package()`
- **Type:** Architecture Enhancement
- **Description:**
  - Orders are prefixed dynamically based on the active payment mode:
    - `ORD-SBX-...` when `doku_mode == "sandbox"`.
    - `ORD-PRD-...` when in production.
    - `ORD-SIM-...` only for mock/demo tests.

---

## Change 4: Watermark & Explicit Warning for Mock Transactions
- **File:** `backend/app/services/customer_router.py`
- **Component:** `get_payment_confirmed_interactive()` and `get_payment_confirmed_text()`
- **Type:** UI/UX & Security Labeling
- **Description:** Added unambiguous disclaimers for simulated/mock orders:
  > `🧪 *[SIMULASI / MOCK DEMO] PEMBAYARAN BERHASIL (SIMULASI)*`  
  > `⚠️ CATATAN PENGUJIAN: Ini adalah transaksi simulasi pengujian. Tidak ada pembayaran riil yang dipotong dan kode voucher ini adalah VOUCHER MOCK (tidak aktif di perangkat Ruijie Hotspot).`

---

## Change 5: Settings Dependency Injection in Customer Router
- **File:** `backend/app/services/customer_router.py`
- **Component:** `CustomerSessionRouter.__init__()`
- **Type:** Refactoring
- **Description:** Added `settings: Any | None = None` parameter to enable deterministic dependency injection in unit tests without mutating global configuration.

---

## Change 6: DOKU GET Method Canonical Signature Builder
- **File:** `backend/app/integrations/doku/checkout.py`
- **Component:** `checkout_get_signature()`
- **Type:** Feature Addition
- **Description:** Implemented official DOKU GET method signature builder for status inquiry endpoints:
  - Canonical format: `Client-Id:{client_id}\nRequest-Id:{request_id}\nRequest-Timestamp:{timestamp}\nRequest-Target:{request_target}`
  - Signature: `HMACSHA256=` + base64(HMAC-SHA256(canonical, secret))

---

## Change 7: DOKU Live Reconciliation Service
- **File:** `backend/app/services/doku_reconciliation.py` (New File)
- **Component:** `DokuReconciliationService`
- **Type:** New Feature
- **Description:**
  - Queries `GET /orders/v1/status/{invoice}` using authenticated HMAC-SHA256 signatures.
  - Enforces exact nominal verification (`doku_amount == order.price_idr`).
  - Verifies `transaction.status == "SUCCESS"`.
  - Atomically transitions order to `OrderStatus.FULFILLED` and `PaymentStatus.PAID`.
  - Issues exactly 1 MOCK voucher using `VoucherSnapshot.from_order()`.
  - Implements complete idempotency: repeated queries return existing voucher without re-issuing.
  - Dispatches fulfillment notice to WhatsApp if customer is in the pilot allowlist.

---

## Change 8: Active Reconciliation on "Cek Status" Button Click
- **File:** `backend/app/services/customer_router.py`
- **Component:** `CustomerSessionRouter.process_input()` (WAITING_PAYMENT state)
- **Type:** Feature Addition & UX Enhancement
- **Description:**
  - When customer taps "Cek Status" (`btn_check_payment`) or texts "cek status", the router automatically queries `DokuReconciliationService.reconcile_order()`.
  - If DOKU reports `SUCCESS`, the session immediately transitions to `PAYMENT_CONFIRMED` and returns the voucher code.
  - If DOKU reports unpaid, the router returns a polite waiting message.

---

## Change 9: Zombie Process Cleanup & Fresh Cloudflare Tunnel
- **Scripts:** `backend/scripts/run_doku_webhook_server.py`, `backend/scripts/run_doku_uvicorn_isolated.py`
- **Type:** DevOps & Reliability Fix
- **Description:**
  - Identified and terminated zombie `cloudflared.exe` process (PID 3736) retrying revoked hostname.
  - Spawned fresh Cloudflare Quick Tunnel: `https://lightning-certainly-worlds-live.trycloudflare.com`.
  - Verified local Uvicorn listening on port 8792 with isolated database `sandbox_test_vault.sqlite`.
