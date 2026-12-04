# BICONNECT M32 — PAYMENT TO VOUCHER & OUTBOX E2E VERIFICATION

**Document Identifier:** `BICONNECT_M32_PAYMENT_TO_VOUCHER_E2E.md`  
**Milestone:** `M32 — Phases E, F & H Complete Flow Verification`  
**Classification:** **`MOCK_VERIFIED`** *(DOKU Sandbox + Mock Voucher Vault + `MockTransport`; ZERO live money, ZERO live Ruijie writes, ZERO live WhatsApp sends)*

---

## 1. Automated Mock End-to-End Flow (`test_02_full_mock_pilot_rehearsal`)

| Hop | Component Verified | Observed Result |
|---:|---|---|
| 1 | `whatsapp-direct-adapter` -> `POST /webhooks/direct-adapter/inbound` | HMAC-SHA256 & Bearer auth validated; dedup recorded (`duplicate=False`) |
| 2 | `CustomerSessionRouter` (`BOT` mode) | `Halo` -> `Paket` -> `BOT_1HARI_5GB` -> `Beli` creates sandbox order (`Rp10,000`, `WAITING_PAYMENT`, `UNPAID`) |
| 3 | Client claim spoof test (`"konfirmasi"`) | Payment stays non-`PAID`; `get_voucher_by_order_id(...)` returns `None` |
| 4 | `POST /api/v1/payments/doku/notify` (signed DOKU Checkout HMAC-SHA256) | Payment transitions to `PAID`; `VoucherFulfillmentService` allocates 1 mock voucher (`5,120 MB` / `1,440 m` / `1 HP`) & enqueues `VOUCHER_ISSUED` outbox row |
| 5 | `BiConnectOutboxWorker.process_once()` -> `DirectAdapterClient` (`MockTransport`) | Atomically claims outbox row (`sent=1`), verifies DB `PaymentStatus.PAID`, dispatches single message (`mock-m32-outbox-001`), second tick idempotently scans `0` |
| 6 | Customer follow-up (`Status` / `Cek Pesanan`) | Restores after simulated restart (`clear_direct_adapter_bridge_caches`) and returns `FULFILLED` + `PAID` + voucher code |
| 7 | `GET /admin/pilot-console` | Reflects matching `latest_order`, `EXHAUSTED` M30.4 audit state, and zero exposed secrets |

---

## 2. Website & Admin Dashboard Real Browser E2E (Phase F — **`VERIFIED`**)

- **Public Web (`public-web/`):** `tsc --noEmit`, `4/4` unit tests, `check-catalog.mjs` (`10/10` BOT catalog parity), SSR build (`8 pages + 404`), and **`57/57` Playwright E2E tests PASS** (`23.9s`, exit `0`) covering all 10 cards, prices/durations/device badges, OrderDialog, WhatsApp encoding, responsive mobile/tablet/desktop viewports, and axe WCAG 2.1 AA checks.
- **Admin Dashboard (`admin-dashboard/`):** `tsc --noEmit`, `38/38` unit tests, Vite build, and **`90/90` Playwright E2E tests PASS** (`2.4m`, exit `0`) covering Basic+Access auth, orders, payments, real inventory, outbox/DOKU/OpsMonitoring (with optional M32 pilot console status card), MAC requests, WhatsApp Simulator integrated E2E, and fail-closed secret guards.
