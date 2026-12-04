# BICONNECT — DOKU PAYMENT GATEWAY PRODUCTION READINESS

**Default Safety Mode:** `BICONNECT_DOKU_MODE=sandbox` and `BICONNECT_DOKU_PRODUCTION_ENABLED=false`  
**Callback Routes (Public via Cloudflare Named Tunnel `api.biconnect.click`):**
- DOKU Checkout: `POST /api/v1/payments/doku/notify` (aliases: `/checkout/notifications`, `/doku/webhook`, `/doku/notify`)
- DOKU SNAP VA: `POST /api/v1/payments/doku/snap-va/notify` (alias: `/doku/va/notifications`)

---

## 1. Fail-Closed Payment & Reconciliation Controls Verified

| Control | Implementation & Observed Proof |
| :--- | :--- |
| **Dual Production Activation Gate** | `checkout_adapter.py` uses `https://api.doku.com` **only** when `environment == "production"` AND `doku_production_enabled == True` (plus non-sandbox credentials enforced by `Settings.validate_production_readiness()`). Otherwise defaults fail-closed to `https://api-sandbox.doku.com`. |
| **Cryptographic Callback Integrity** | Checkout notifications verify HMAC-SHA256 signatures; SNAP VA verifies symmetric HMAC-SHA512 signatures. Invalid signatures return HTTP 401/403 before mutating orders (`test_doku_notification_webhook` 10/10 PASS, `test_doku_snap_auth` 3/3 PASS). |
| **Strict Server-Side Amount Validation** | Order creation enforces canonical backend catalog pricing (`backend/app/domain/packages.py`); webhooks reject amount mismatches (verified on `1HARI_5GB = Rp 11.000` vs forged values). |
| **Reconciliation Alignment** | Fixed `doku_reconciliation.py` attribute lookup (`doku_mode`), masked customer phone logging, and gated reconciliation WhatsApp dispatch strictly to `api_co_id_mode in ("PILOT", "LIVE")` (`test_doku_reconciliation` 7/7 PASS). |
| **Webhook Dependency Override Compatibility** | `doku_webhook.py` `_resolve_settings` cleanly respects runtime `request.app.state.settings` & FastAPI `dependency_overrides` (`test_orders` 9/9 SQLite PASS, `benchmark_workload.py` 40/40 concurrent callbacks `0` errors). |
| **Atomic Fulfillment Mutex & Idempotency** | Duplicate DOKU webhooks never consume extra stock or issue duplicate vouchers (`Scenario C` & `Scenario D` PASS; 40 concurrent callbacks `0` SQLite lock errors). |
| **Refund Settlement Evidence Gate** | Production refund finalization refuses unverified status keywords (`SETTLED`, `TRANSFER`, `DISBURSED` alone) unless accompanied by `REFUND_VERIFIED`, `verifier_id`, or `PROVIDER_API_CHECKED` (`test_refund_semantics` 13/13 PASS, `test_06` PASS). |
| **Admin Real-Time Ops Visibility** | `GET /admin/ops-health-panel` surfaces masked recent DOKU callbacks, failed refunds, awaiting-stock orders, and active system alerts behind Basic Auth + Cloudflare Access (`OpsMonitoring.tsx`, `test_08` PASS). |

---

## 2. Production Cutover Checklist (Awaiting Operator Approval)

1. Obtain DOKU Live Merchant KYC approval & production `Client ID` + `Shared Secret Key`.
2. Register permanent notification URLs on DOKU Back Office (`https://api.biconnect.click/api/v1/payments/doku/notify`).
3. Set in `/etc/biconnect/biconnect.env`:
   - `BICONNECT_DOKU_MODE=production`
   - `BICONNECT_DOKU_PRODUCTION_ENABLED=true`
   - `BICONNECT_DOKU_CHECKOUT_CLIENT_ID=<REAL_CLIENT_ID>`
   - `BICONNECT_DOKU_CHECKOUT_SECRET_KEY=<REAL_SECRET_KEY>`
   - `BICONNECT_DOKU_NOTIFICATION_URL=https://api.biconnect.click/api/v1/payments/doku/notify`
4. Restart `biconnect-backend` and execute controlled 1-voucher pilot transaction (`1HARI_5GB` at `Rp 11.000`) to confirm live webhook signature, allocation, and settlement reconciliation.
