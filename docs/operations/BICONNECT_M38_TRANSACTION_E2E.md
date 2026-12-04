# BiConnect M38 Transaction E2E

**Status:** `PARTIAL`  
**Evidence date:** 2026-12-02

## Work completed

- Wired the interactive mock purchase path to the existing `CheckoutPaymentAdapter` only when DOKU sandbox checkout is enabled and access has been explicitly confirmed.
- Persisted the returned payment reference, URL, and expiry. Checkout responses with a mismatched invoice/amount, missing HTTPS URL, or absent/invalid/elapsed expiry are rejected.
- Reused both `UNPAID` and `WAITING_CONFIRMATION` orders to prevent repeated button clicks from creating another order or DOKU intent.
- Rejected a validly signed success callback after the persisted payment expiry, transitioning the order to `CANCELLED` / `EXPIRED`.
- Kept callback authentication, order lookup, amount validation, callback replay protection, mock Ruijie fulfillment, and customer scoping in the transaction flow.

## Files modified

- `backend/app/services/whatsapp_catalog_bot.py`
- `backend/app/domain/customer_store.py`
- `backend/app/integrations/doku/checkout_adapter.py`
- `backend/app/api/doku_webhook.py`
- `backend/tests/test_m35_interactive_mock_e2e.py`
- `backend/tests/test_doku_checkout_url_flow.py`

## Tests and results

| Validation | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| M35 interactive checkout/callback/mock voucher E2E | 1 | 0 | 0 |
| DOKU Checkout adapter/webhook focused module | 7 | 0 | 0 |
| Combined M33/M34/M35/DOKU focused run | 16 | 0 | 0 |
| Full backend regression | 1,201 | 0 | 226 |

The focused transaction flow uses a locally mocked DOKU HTTP response and a locally generated HMAC-signed synthetic callback. It verifies Rp135000 server pricing, duplicate click reuse, wrong signature rejection, expired callback rejection, successful mock fulfillment, and callback replay idempotency.

## Evidence and remaining blockers

- No DOKU network request was made. DOKU sandbox endpoint acceptance and a genuine sandbox checkout link are not independently verified.
- No payment was made, and no real Ruijie voucher was issued.
- Mock voucher fulfillment and status queries passed against a temporary SQLite database.
- Production payments and voucher issuance remain separately unauthorized.

## Security and deployment state

- The sandbox test explicitly enabled DOKU sandbox configuration and patched the HTTP client; `--network none` prevented external access.
- Ruijie was mock-only, live writes disabled, emergency stop active, and live Baileys outbound unauthorized.
- No deployment or production database was accessed.
