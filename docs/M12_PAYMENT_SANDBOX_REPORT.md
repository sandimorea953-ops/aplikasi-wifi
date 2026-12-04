# BICONNECT — M12 PAYMENT SANDBOX INTEGRATION REPORT

**Status:** `M12_PAYMENT_SANDBOX_VERIFIED`  
**Deployment Status:** `BICONNECT_M11_M14_SAFE_PRODUCTION_DEPLOYED` (`v2026.11.11-m11-m14-safe-r2`)  
**Business Status:** `BICONNECT_SANDBOX_COMPLETE_LIVE_ACTIVATION_BLOCKED`  
**Date:** 2026-11-11  
**Workspace:** `C:\Users\CYBORG\BiConnect`

---

## 1. Payment Provider Coverage & Safe Production Posture

| Provider / Channel | Local / Sandbox Status | Live VPS Production Status |
|---|---|---|
| DOKU Checkout (Non-SNAP Hosted Portal & QRIS) | `SANDBOX LIVE VERIFIED` (`BRN-0263-1794073426178`, HTTP `200` on `https://api-sandbox.doku.com/checkout/v1/payment`) | `DISABLED SAFE` (`BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_DOKU_PRODUCTION_ENABLED=false`, `BICONNECT_DOKU_CHECKOUT_ENABLED=false`) |
| DOKU SNAP VA / SNAP QRIS | `UNVERIFIED_PENDING_ENTITLEMENT` (`BICONNECT_DOKU_SNAP_ENABLED=false`) | `DISABLED SAFE` (`BICONNECT_DOKU_SNAP_ENABLED=false`) |
| Midtrans Sandbox Adapter (`app/integrations/midtrans`) | `PRESERVED` (non-regression verified) | `DISABLED / SANDBOX` (`midtrans_enabled=false`) |

---

## 2. Payment Safety & Reconciliation Fixes Deployed

1. **`CheckoutPaymentAdapter` Activation Gate (`backend/app/integrations/doku/checkout_adapter.py`):**
   - `is_enabled()` and `create_payment()` enforce `settings.doku_checkout_enabled`, confirmed live on VPS isolated check (`CheckoutPaymentAdapter(cfg).is_enabled() == False`).
2. **Webhook Monetary, Currency & State Integrity (`backend/app/api/doku_webhook.py`):**
   - Added `_parse_exact_idr_amount()` using `decimal.Decimal`, rejecting fractional/malformed amounts (`11000.50`) with HTTP `409`.
   - Enforced `IDR` currency validation (`409`), terminal/non-payable order state rejection (`_TERMINAL_NON_PAYABLE_STATES` + `PaymentStatus.EXPIRED` -> `409`), and deterministic SNAP VA fallback lookup (`ORDER BY created_at DESC LIMIT 1`).
3. **Reconciliation Resilience & Single-Delivery Guarantee (`backend/app/services/doku_reconciliation.py`):**
   - Caught `httpx.HTTPError` cleanly in `query_status_api()`.
   - Claimed `outbox_id` atomically when `notify_whatsapp=True` before direct WhatsApp send and marked `SENT` on success, eliminating duplicate WhatsApp dispatch by `BiConnectOutboxWorker`.

---

## 3. Verification Evidence

- Live DOKU Sandbox API Preflight (`doku_sandbox_preflight.py --test-checkout-invoice --json`): HTTP `200`, `INV-PREFLIGHT-E2CF4037` (`Rp6.000`), URL `https://staging.doku.com/checkout-link-v2/35b2e46fc3eb47e28fc3fc9f77f7a43020262211192234929`, `database_customer_vault_unmodified: true`.
- VPS endpoint guard post-deploy (`127.0.0.1:8792`): `POST /api/v1/payments/doku/notify` unsigned -> `503` (credentials disabled/fail-closed); `POST /orders` -> `503` (`STOP_SALE`).
- Full DOKU/Payments tests in `825` PASS local suite + `test_m12_checkout_flag_decimal_currency_terminal_guards_and_reconcile_dedup` PASS both locally and on VPS `v2026.11.11-m11-m14-safe-r2`.
