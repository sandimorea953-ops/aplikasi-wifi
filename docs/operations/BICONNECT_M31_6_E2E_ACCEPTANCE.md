# BICONNECT M31.6 — E2E ACCEPTANCE & TEST VERIFICATION REPORT

**Document Identifier:** `BICONNECT_M31_6_E2E_ACCEPTANCE.md`  
**Milestone:** `M31.6 — Approved Commercial Catalog Migration & End-to-End Validation`  
**Approval Version:** `M31.6-OPERATIONAL-APPROVED-2026-12-02`  
**Baseline Git HEAD:** `b1091f150a261cfbb805df72d301af8a1c8fb343` (dirty working tree across approved catalog/UI/test changes)  
**Verification Date:** `2026-12-02` (`+07:00`)

---

## 1. Consolidated Test & Build Execution Matrix

All backend, frontend, Playwright browser, WhatsApp adapter, dependency, and release bundle checks below were executed cleanly against the migrated codebase in offline sandbox/mock mode (zero live payments, zero live WhatsApp traffic, zero live Ruijie Cloud mutations):

| Component / Suite | Command / Runner | Executed | Pass | Fail | Skip | Exit | Outcome |
|---|---|---:|---:|---:|---:|---:|---|
| **Backend Full Regression** | `& "...python.exe" backend/scripts/run_all_backend_tests.py` *(post-final-edit, `BypassSandbox: true`)* | **1,390** *(of 1,613 discovered / 127 modules)* | **1,390** | **0** | **223** *(PG companion)* | `0` | **PASS** *(408.81s)* |
| **Targeted M31.6 & Fulfillment Fix** | `python.exe -m unittest test_m11_m14... test_m16_2... test_real_voucher... test_m31_6...` | **29** | **29** | **0** | **0** | `0` | **PASS** *(14.736s)* |
| **Public Web Unit + Parity + Build** | `npm run typecheck`, `npm run test:unit`, `node scripts/check-catalog.mjs`, `npm run build` | **4** unit + parity + 8 SSR pages | **PASS** | **0** | **0** | `0` | **PASS** *(10/10 catalog parity)* |
| **Public Web Playwright E2E** | `npx playwright test` in `public-web/` *(`BypassSandbox: true`)* | **57** | **57** | **0** | **0** | `0` | **PASS** *(27.7s)* |
| **Admin Dashboard Unit + Build** | `npm run typecheck`, `npm run test:unit`, `npm run build` | **38** unit + Vite build | **38** | **0** | **0** | `0` | **PASS** |
| **Admin Dashboard Playwright E2E** | `npx playwright test` in `admin-dashboard/` *(`BypassSandbox: true`)* | **90** | **90** | **0** | **0** | `0` | **PASS** *(2.3m)* |
| **WhatsApp Direct Adapter** | `npm test` in `whatsapp-direct-adapter/` *(`BypassSandbox: true`, `MockTransport`)* | **29** | **29** | **0** | **0** | `0` | **PASS** *(625.2ms)* |
| **PostgreSQL Companion Suite** | Docker / PostgreSQL port `5432` preflight | **0** | **0** | **0** | **223** | N/A | **`POSTGRESQL_NOT_EXECUTED`** |

---

## 2. Positive Commercial Migration & E2E Flow Coverage

Verified in [`backend/tests/test_m31_6_approved_catalog_migration.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_m31_6_approved_catalog_migration.py) and `public-web/tests/website.spec.ts` / `admin-dashboard/tests/admin.spec.ts`:

1. **Approved 10-Package BOT Storefront & API Parity:** `project_website_catalog()`, `public-web/src/features/packages/catalog.json`, `GET /admin/packages?catalog=BOT`, and `CustomerSessionRouter(catalog_mode="BOT")` all expose the exact 10 approved `ACTIVE` BOT SKUs (`BOT_8JAM_2GB` .. `BOT_3AKUN_200GB`) with matching Rp5,000–Rp200,000 prices, quotas, validities, and device limits (`1`/`2`/`3` HP).
2. **Historical Legacy Continuity (Non-Destructive):** Seeded legacy order `ORD-HIST-LEGACY-7H25` (`7HARI_25GB`, `Rp40,000`) and voucher `VC-HIST-7H25` remain readable via `/api/customer/orders/{order_id}/status` and fulfillable in `VoucherFulfillmentService` without retroactive price/quota mutation.
3. **Full End-to-End Purchase Lifecycle (`BOT_7HARI_30GB` — Decision B Replacement):**
   - Customer creates order (`Rp30,000`, `201`) -> authenticated DOKU sandbox webhook settles payment (`200`) -> mock voucher allocated in isolated SQLite vault -> `DirectAdapterClient` (`httpx.MockTransport`) dispatches WhatsApp notification (`DISPATCHED`, `mock-m316-1`) -> customer retrieves authorized voucher (`COMPLETED`).
4. **Admin Dual Catalog Switcher:** Verified `/admin/packages?catalog=BOT` (`10` items) and `LEGACY` (`8` items) rendering cleanly across `admin-dashboard`.

---

## 3. All 14 Negative Security & Boundary Scenarios (`PASS`)

Verified in `TestM316ApprovedCatalogMigration.test_04_all_14_negative_checkout_payment_fulfillment_and_safety_scenarios` (`test_m31_6_approved_catalog_migration.py`):

| # | Scenario Tested | Expected Guard & Status | Result |
|---:|---|---|---|
| 1 | Deprecated legacy SKU on `/api/customer/orders` & `/orders` (`BOT` mode) | Rejected (`400`) across all 8 `PACKAGES` entries | **PASS** |
| 2 | Conflicted Ruijie group legacy checkout (`7HARI_25GB` referencing preserved `ug=430317`) | Rejected (`validate_package_for_commercial_checkout -> False`) | **PASS** |
| 3 | Client price tampering (`price_idr: 1000` on `BOT_30HARI_80GB`) | Rejected (`422` extra/immutable pricing validation) | **PASS** |
| 4 | Fulfilling tampered `OrderSnapshot` (altered `price_idr` / `duration_minutes`) | Raises `FulfillmentMismatchError` | **PASS** |
| 5 | Voucher `max_devices` mismatch vs order snapshot (`3` vs `1`) | Raises `FulfillmentMismatchError` | **PASS** |
| 6 | `MOCK_ONLY` SKUs (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`) on storefront & checkout | Absent from `public-web`; rejected (`400`); blocked on BOT router (`PACKAGE_UNAVAILABLE_MOCK_ONLY`) | **PASS** |
| 7 | `BLOCKED_PACKAGES` (`1HARI_2GB`, `BOT_24JAM_6GB`, `24JAM_6GB`) & `NONEXISTENT_SKU` | Rejected (`400`) | **PASS** |
| 8 | Invalid DOKU Checkout HMAC-SHA256 signature | Rejected (`403`) | **PASS** |
| 9 | Underpayment callback (`Rp50,000` for `Rp80,000` order) | Rejected (`409`); zero voucher allocated | **PASS** |
| 10 | Duplicate DOKU paid webhook delivery | Idempotent (`200`); single voucher retained | **PASS** |
| 11 | Duplicate `VoucherFulfillmentService.fulfill_order` invocation | Returns `ALREADY_FULFILLED` with identical voucher code | **PASS** |
| 12 | Production-mode stock depletion (`ORD-PRD-NOSTOCK-01`, `0` stock) | Transitions cleanly to `PAID_AWAITING_STOCK`, returns `None` voucher (never fabricates) | **PASS** |
| 13 | Unverified/unpaid WhatsApp dispatch attempt | Raises `UnverifiedPaymentBypassError` | **PASS** |
| 14 | `BICONNECT_STOP_SALE_ENABLED=true` on customer checkout | Blocked (`503`) | **PASS** |
