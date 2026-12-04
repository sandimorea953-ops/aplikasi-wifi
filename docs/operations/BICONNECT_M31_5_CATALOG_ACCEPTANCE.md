# BICONNECT M31.5 — CANONICAL CATALOG STAGING ACCEPTANCE REPORT

**Document Identifier:** `BICONNECT_M31_5_CATALOG_ACCEPTANCE.md`  
**Milestone:** `M31.5 — Business Sign-Off Preparation, PostgreSQL Recovery & Release Provenance (Phases 3 & 5)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Verification Date:** `2026-12-01` (`+07:00`)  
**Verdict:** **Cross-layer technical SSOT & fail-closed guards PASSED (`69/69` targeted tests + web parity check `EXIT=0`)** *(Commercial Decisions A–D remain **Pending operator business approval**; existing pricing unchanged.)*

---

## 1. Cross-Layer Canonical Projection Matrix (`CANONICAL_CATALOG_REGISTRY`)

Verified across all seven BiConnect architectural surfaces in [`backend/app/domain/packages.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py) and [`backend/tests/test_m31_5_catalog_acceptance.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_m31_5_catalog_acceptance.py):

| Surface | Integration Source | Catalog Projection / Behavior Verified | Conflict & Unapproved Handling | Test Result |
|---|---|---|---|---|
| **Website (`public-web`)** | `project_website_catalog()` vs. [`catalog.json`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/catalog.json) & [`check-catalog.mjs`](file:///C:/Users/CYBORG/BiConnect/public-web/scripts/check-catalog.mjs) | Exact `8`-item parity (`price_idr`, `quota_mb`, `duration_minutes`, `max_devices`, `mock_only`), zero `user_group_id` / `auth_profile_id` leaked. | Preserves existing 8 display cards without auto-publishing 10 BOT packages; checkout remains fail-closed blocked in production. | **PASS** (`test_01` + `check-catalog.mjs` `EXIT=0`) |
| **WhatsApp BOT (`CustomerSessionRouter`)** | `project_bot_catalog()` + `CustomerSessionRouter` (`BICONNECT_CATALOG_MODE=BOT`) | Identical `10`-SKU ordering and authoritative IDR pricing (`BOT_8JAM_2GB`..`BOT_3AKUN_200GB`). | Legacy/conflicted/blocked SKUs excluded from canonical `BOT_PACKAGES`. | **PASS** (`test_02`) |
| **Customer Checkout (`POST /api/customer/orders`) & Legacy Checkout (`POST /orders`)** | [`customer_checkout.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/customer_checkout.py) & [`orders.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/orders.py) | Accepts all `10` approved `BOT_PACKAGES` in `environment="production"` with exact server-side `price_idr`, `quota_mb`, `duration_minutes`. | Rejects all `8` legacy/conflicted/`MOCK_ONLY` SKUs (`400`) and all `4` blocked SKUs in `BLOCKED_PACKAGES` (`400`/`422`). | **PASS** (`test_03`) |
| **Admin Dashboard (`GET /admin/packages`)** | [`admin.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/admin.py) (`project_admin_catalog`) | Exact parity across `?catalog=LEGACY` (`8`), `?catalog=BOT` (`10`), `?catalog=ALL` (`18`). | Separates legacy vs. verified BOT catalogs cleanly for operator inspection. | **PASS** (`test_02`) |
| **Ruijie Mapping & Auto-Replenishment** | `project_ruijie_mappings()`, `find_user_group_conflicts()`, [`ruijie_replenishment.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/services/ruijie_replenishment.py) | `OFFICIAL_REPLENISHMENT_POLICIES` derives `user_group_id`, 32-digit `auth_profile_id`, and `display_name` strictly from `BOT_PACKAGE_BY_CODE`. | Flags shared group collisions `{430305, 430316, 430317}`; marks all legacy SKUs `purchasable_in_production=False`. | **PASS** (`test_01`, `test_02`) |
| **Payment Snapshots (`OrderSnapshot` & `DOKU Webhook`)** | [`order_snapshot.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/order_snapshot.py) & [`doku_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/doku_webhook.py) | Freezes authoritative amount/quota/duration at order creation; `validate_payment_amount` rejects even `1` IDR deviation (`FulfillmentMismatchError` / `409`). | Underpaid/tampered webhooks never trigger fulfillment. | **PASS** (`test_04`, `test_m31_4`) |
| **Voucher Fulfillment (`VoucherFulfillmentService`)** | [`voucher_fulfillment.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/services/voucher_fulfillment.py) | Cross-checks order `price_idr`, `quota_mb`, and catalog eligibility prior to mock/inventory allocation (`validate_order_voucher_match`). | Raises `FulfillmentMismatchError` on price tampering, quota tampering, device tampering, or blocked SKU (`BOT_24JAM_6GB`). | **PASS** (`test_04`) |

---

## 2. M31.5 Regression Command Evidence

No files inside `backend/app/`, `public-web/`, `admin-dashboard/`, or `whatsapp-direct-adapter/` were edited in M31.5 (`backend/tests/test_m31_5_catalog_acceptance.py` and operational reports only). Affected catalog, checkout, fulfillment, replenishment, and web catalog parity checks were executed fresh after writing `test_m31_5_catalog_acceptance.py`:

1. **Targeted Backend Catalog, Checkout & Fulfillment Suite (`69/69 PASS`, `EXIT=0`):**
   ```powershell
   $env:PYTHONPATH = "C:\Users\CYBORG\BiConnect\backend\.venv\Lib\site-packages;C:\Users\CYBORG\BiConnect\backend"
   & "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" -m pytest `
     backend/tests/test_m31_5_catalog_acceptance.py `
     backend/tests/test_m31_4_sandbox_e2e_acceptance.py `
     backend/tests/test_m31_3_catalog_reconciliation.py `
     backend/tests/test_catalog_consistency_master.py `
     backend/tests/test_packages_contract.py `
     backend/tests/test_bot_packages_readiness.py `
     backend/tests/test_ruijie_replenishment.py `
     backend/tests/test_voucher_fulfillment_service.py `
     backend/tests/test_independent_price_integrity.py -v
   ```
   - **Observed Result:** `69 passed, 1 warning in 15.48s` (`EXIT=0`; `BypassSandbox: true` required because Windows `socket.socketpair()` inside Python `asyncio.ProactorEventLoop` blocked inside the terminal sandbox).
2. **Website Catalog Build-Time Parity (`EXIT=0`):**
   ```powershell
   Push-Location public-web; node scripts/check-catalog.mjs; Pop-Location
   ```
   - **Observed Result:** `All eight public packages match the backend catalog. No environment files loaded. EXIT=0`.
3. **Untouched Application Suites Verified at M31.4 (Same Source State):**
   - Full backend suite ([run_all_backend_tests.py](file:///C:/Users/CYBORG/BiConnect/backend/scripts/run_all_backend_tests.py)): `125` modules, `1,382 PASS, 0 FAIL, 223 SKIP`, `440.80s`, `exit=0`.
   - WhatsApp direct adapter (`npm --prefix whatsapp-direct-adapter test`): `29 PASS, 0 FAIL, 0 SKIP`, `623.5ms`, `exit=0` (`MockTransport` only).
   - `public-web` unit (`4 PASS`), build OK, Playwright (`57 PASS`).
   - `admin-dashboard` unit (`38 PASS`), build OK, Playwright (`72 PASS`).
   - PostgreSQL companion tests (`223` tests): **`POSTGRESQL_NOT_EXECUTED`**.
