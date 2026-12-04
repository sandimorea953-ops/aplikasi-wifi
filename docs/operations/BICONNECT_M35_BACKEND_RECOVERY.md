# BiConnect M35 Backend Recovery

**Status:** `M35_INTERACTIVE_MOCK_VERIFIED`  
**Evidence date:** 2026-12-02

## Work completed

- Preserved a pre-execution snapshot outside the repository at `C:\Users\CYBORG\.copilot\session-state\369110a9-dbde-49db-a97d-96143f72630f\files\m35-m40-pre-execution-20261202-204257`. It records the tracked patch, Git status/history manifests, and copies of untracked files. Protected `.private`, `.env`, and authentication material were excluded from the isolated test tree.
- Fixed customer-scoped inbound deduplication, interactive text aliases, and unpaid-order lookup/atomic reuse.
- Wired the interactive mock checkout to the existing DOKU Checkout adapter only when sandbox checkout is explicitly enabled and access is confirmed. No live request was made; tests replace the HTTP call with a synthetic response.
- Validated DOKU response invoice, exact integer amount, HTTPS URL presence, and future expiry before storing a checkout URL.
- Reused `WAITING_CONFIRMATION` orders on repeated purchase clicks and rejected signed callbacks for expired orders.
- Kept synthetic fulfillment in Ruijie mock mode; callback replay remains idempotent.
- Corrected test-runner pass/skip accounting and removed a misleading skip-summary label. Tests requiring private historical state or unavailable tools now skip explicitly in isolated workspaces.

## Files modified for this recovery

- `backend/app/domain/customer_store.py`
- `backend/app/services/whatsapp_catalog_bot.py`
- `backend/app/integrations/doku/checkout_adapter.py`
- `backend/app/api/doku_webhook.py`
- `backend/scripts/run_all_backend_tests.py`
- `backend/tests/test_m35_interactive_mock_e2e.py`
- `backend/tests/test_doku_checkout_url_flow.py`
- `backend/tests/test_m34_1_pairing_and_pilot_gates.py`
- `backend/tests/test_m34_3_jid_and_preflight.py`
- `backend/tests/test_m32_1_corrected_roles_mock.py`
- `backend/tests/test_m15_1_deployment_safety.py`
- `backend/tests/test_m15_1_historical_read_compatibility.py`

The pre-existing M35 adapter and lifecycle changes are described in [Recovery Audit](./BICONNECT_M35_RECOVERY_AUDIT.md).

## Tests and results

| Validation | PASS | FAIL | SKIP | Notes |
|---|---:|---:|---:|---|
| Full backend suite | 1,201 | 0 | 226 | 137 modules; 1,427 discovered |
| Focused M33/M34/M35/DOKU set | 16 | 0 | 0 | Mock checkout, signed callback, expiration, mock fulfillment |
| Python `compileall` for app/tests/scripts | 1 | 0 | 0 | Run in isolated Linux Docker |
| Adapter Node suite | 49 | 0 | 0 | Includes M34 regression and M35 payload/parser cases |
| Scoped strict TypeScript check | 1 | 0 | 0 | Adapter source plus M35 test |

The 226 skips comprise 222 PostgreSQL companion skips and four isolated-environment prerequisites: private M30.4 pilot ledger, linked-device credentials, protected backend environment/ledger, and Git history for a historical-reader test. Skips are not counted as passes. The final backend run exited successfully with zero test failures, errors, or import errors.

The Docker backend tests ran with `--network none`, from a sanitized copy of the repository. The DOKU Checkout call in the M35 E2E was mocked; callback bytes were signed locally. No external payment, voucher issuance, WhatsApp message, or deployment occurred.

## Evidence and remaining blockers

- Full results: [M35 E2E Test Results](./BICONNECT_M35_E2E_TEST_RESULTS.md) and [M38 Transaction E2E](./BICONNECT_M38_TRANSACTION_E2E.md).
- The mock journey verified the canonical price `BOT_30HARI_150GB_1HP = Rp135000`, duplicate-click reuse, exact callback amount/order checks, invalid signature rejection, expired payment rejection, mock voucher fulfillment, replay handling, and customer isolation.
- Native controls have not been tested on an actual recipient WhatsApp client. The adapter default remains text-only.
- DOKU sandbox API acceptance and a real sandbox checkout link remain unverified; the checkout HTTP response was synthetic.

## Security and deployment state

- Test assertions retained `STOP_SALE=true`, live writes disabled, DOKU sandbox mode, Ruijie mock mode, live Baileys outbound unauthorized, and an active test emergency-stop file.
- The last local health observation during the audit reported the emergency stop active and backend sync healthy. No live-send endpoint was called.
- Historical M34.4 pilot budgets, linked credentials, and WhatsApp identity were not changed.
- No production deployment was performed. M35 mock verification is not production authorization.
