# BICONNECT M31.4 — END-TO-END SANDBOX ACCEPTANCE, REGRESSION & SECURITY RESULTS

**Document Identifier:** `BICONNECT_M31_4_E2E_SECURITY_RESULTS.md`  
**Milestone:** `M31.4 — Catalog Source of Truth, PostgreSQL Acceptance & Release Finalization (Phases 5 & 6)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Verification Date:** `2026-12-01` (`+07:00`)

---

## 1. Safety Invariant Verification (Pre- & Post-Execution)

| Control | Source / Verification Path | Observed Value | Status |
|---|---|---|---|
| `BICONNECT_STOP_SALE_ENABLED` | `.private/staging.env`, `.private/whatsapp-direct-adapter/adapter.local.env`, `deploy/vps.safe-staging.env.example` | `true` | **Implemented and verified** |
| `BICONNECT_LIVE_WRITES_DISABLED` | `.private/staging.env`, `.private/whatsapp-direct-adapter/adapter.local.env` | `true` | **Implemented and verified** |
| `BICONNECT_DOKU_MODE` | `.env`, `.private/staging.env`, `.private/whatsapp-direct-adapter/adapter.local.env`, `Settings` default | `sandbox` | **Implemented and verified** |
| `BICONNECT_RUIJIE_MODE` | `.private/ruijie_api.env`, `.private/staging.env`, `.private/whatsapp-direct-adapter/adapter.local.env`, `Settings` default | `mock` | **Implemented and verified** |
| `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED` / `BICONNECT_DIRECT_ADAPTER_MODE` | `.private/whatsapp-direct-adapter/adapter.local.env` | `false` / `MOCK` | **Implemented and verified** |
| Emergency Stop File | `.private/api-co-id-pilot.stop` | `M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z` | **Implemented and verified** |
| WhatsApp Trial Ledger | `.private/whatsapp-direct-adapter/adapter.sqlite` (`trial_budget`) | `TRIAL-M30-4-001` (`EXHAUSTED`, `1/1`), `TRIAL-M30-4-002` (`EXHAUSTED`, `1/1`) | **Implemented and verified** |
| Production Sender Block & Revoked Sender | `whatsapp-direct-adapter/src/config.ts` | `BLOCKED_PRODUCTION_PHONE='6285121114667'`, `REVOKED_TEST_SENDERS=['62895618314660']` | **Implemented and verified** |

---

## 2. Phase 5 — Full End-to-End Sandbox Purchase & Security Flow

Verified in [`backend/tests/test_m31_4_sandbox_e2e_acceptance.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_m31_4_sandbox_e2e_acceptance.py) (`[68/125] test_m31_4_sandbox_e2e_acceptance ... PASS (3 passed, 0 skipped, 0 failed, 0 errors in 4.16s)`):

1. **Canonical Catalog -> Projections Consistency (`test_01_single_source_of_truth_projections_and_replenishment_sync`)**:
   - Verifies `CANONICAL_CATALOG_REGISTRY` matches `ALL_PACKAGES` (`18`), `project_website_catalog()` matches `PACKAGES` (`8`), `project_bot_catalog()` matches `BOT_PACKAGES` (`10`), `project_admin_catalog` returns `10`/`8`/`18`, `find_user_group_conflicts()` identifies `{430305, 430316, 430317}`, and `OFFICIAL_REPLENISHMENT_POLICIES` mirrors `BOT_PACKAGE_BY_CODE` attributes (`user_group_id`, `auth_profile_id`, `display_name`).
2. **Sandbox E2E Purchase Lifecycle (`test_02_full_sandbox_e2e_checkout_pipeline_to_whatsapp_mock_and_admin_monitoring`)**:
   - **Catalog -> Customer Checkout -> Order Creation:** `GET /api/customer/packages` feeds `POST /api/customer/orders` for `BOT_30HARI_150GB_1HP` (`Rp135,000`), rejects tampered client `price_idr` (`HTTP 422`), and returns `ORD-SBX-...` with QRIS payload and short-lived `retrieval_token`.
   - **Unpaid & Underpayment Security Gates:** Blocks unpaid dispatch (`UnverifiedPaymentBypassError`) and rejects an underpaid signed DOKU webhook (`Rp35,000` vs `Rp135,000`) with HTTP `409` without issuing a voucher.
   - **Verified Callback -> Fulfillment Mock -> Outbox:** Authentic HMAC-signed DOKU webhook (`Rp135,000`) idempotently fulfills exactly 1 voucher (`customer_vouchers`) and enqueues an outbox record (`notification_outbox`).
   - **WhatsApp Direct Adapter MockTransport Dispatch:** `DirectAdapterClient` dispatches once over `httpx.MockTransport` with HMAC-signed headers (`X-Service-Auth`, `X-Signature`), returning `DISPATCHED` without opening any live WhatsApp socket.
   - **Masked vs. Token-Authorized Customer Retrieval:** Unauthenticated `/api/customer/orders/{order_id}/status` and `/api/customer/vouchers/lookup` mask `hotspot_password` (`authorized=False`), while `token` unlocks exact `voucher_code` and `hotspot_password`.
   - **Admin Monitoring:** Authenticated `/admin/packages?catalog=BOT` (`10` items) and `/admin/overview` both return HTTP `200`.
3. **Production Fail-Closed Guards (`test_03_mock_only_and_unavailable_packages_fail_closed`)**:
   - Verifies `environment="production"` rejects `30HARI_140GB_2HP`, `30HARI_190GB_3HP`, `BOT_24JAM_6GB`, `7HARI_25GB`, and `NONEXISTENT` on `POST /api/customer/orders` with HTTP `400`.

---

## 3. Phase 6 — Complete Verification Matrix (Post-Final-Edit)

| Component / Suite | Exact Command | DISCOVERED / EXECUTED | PASS | FAIL | SKIP | ERR / TIMEOUT | Elapsed | Exit Code | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| **Full Backend Regression (SQLite WAL + Unit + E2E)** | `& "...python.exe" backend/scripts/run_all_backend_tests.py` *(start `2026-12-01T17:00:22.9618040+07:00`, end `2026-12-01T17:07:49.3848261+07:00`)* | `125` modules / `1605` discovered / `1382` executed | **1382** | **0** | **223** *(PG companion)* | `0` / `0` | `440.80s` | `0` | **Implemented and verified** |
| **PostgreSQL Acceptance Suite** | `backend/scripts/run_postgres_tests.py` *(requires running PostgreSQL on `5432`)* | `0` executed (`223` PG tests skipped) | `0` | `0` | **223** | — | — | — | **Not executed** *(Blocked by external dependencies)* |
| **WhatsApp Direct Adapter** | `npm --prefix whatsapp-direct-adapter test` | `29` executed | **29** | **0** | **0** | `0` / `0` | `623.5ms` | `0` | **Implemented and verified** |
| **Public Web — TypeScript + Unit + Catalog Parity + Build** | `npm --prefix public-web run typecheck`, `npm --prefix public-web run test:unit`, `node public-web/scripts/check-catalog.mjs`, `npm --prefix public-web run build` | `4` unit + `8` catalog checks + build (`8` routes + `404`) | **12** | **0** | **0** | `0` / `0` | — | `0,0,0,0` | **Implemented and verified** |
| **Public Web — Playwright UI Suite** | `npm --prefix public-web exec playwright test` | `57` executed | **57** | **0** | **0** | `0` / `0` | `29.3s` | `0` | **Implemented and verified** |
| **Admin Dashboard — TypeScript + Unit + Build** | `npm --prefix admin-dashboard run typecheck`, `npm --prefix admin-dashboard run test:unit`, `npm --prefix admin-dashboard run build` | `38` unit + Vite production bundle | **38** | **0** | **0** | `0` / `0` | — | `0,0,0` | **Implemented and verified** |
| **Admin Dashboard — Playwright UI Suite** | `npm --prefix admin-dashboard exec playwright test` | `72` executed | **72** | **0** | **0** | `0` / `0` | `1.1m` | `0` | **Implemented and verified** |
| **Runtime Dependency Lock Check** | `python deploy/scripts/verify_runtime_dependencies.py` | `9` pinned distributions | **9** | **0** | **0** | `0` / `0` | — | `0` | **Implemented and verified** |
| **Source Secret & Token Scan** | `Select-String` across `1224` unique tracked + workspace source/deploy files | `1224` files scanned | **1224** | **0** *(0 hits)* | `0` | `0` / `0` | — | `0` | **Implemented and verified** |
| **Release Archive Provenance & Tarball Secret Scan (`v0.31.4-rc1`)** | `verify_release_manifest.verify(..., "v0.31.4-rc1")` + byte regex scan | `217` bundled files | **217** | **0** *(0 hits)* | `0` | `0` / `0` | — | `0` | **Implemented and verified** |

---

## 4. Selected Key Backend Module Results (from `task-666` Run)

| Module Index & Name | Result Summary |
|---|---|
| `[2/125] test_admin` | `PASS (34 passed, 17 skipped, 0 failed, 0 errors in 75.71s)` |
| `[5/125] test_all_package_integrity` | `PASS (13 passed, 0 skipped, 0 failed, 0 errors in 10.38s)` |
| `[20/125] test_bot_packages_readiness` | `PASS (4 passed, 0 skipped, 0 failed, 0 errors in 0.00s)` |
| `[23/125] test_catalog_consistency_master` | `PASS (8 passed, 0 skipped, 0 failed, 0 errors in 0.01s)` |
| `[30/125] test_doku` .. `[38/125] test_doku_whatsapp_critical_boundary` | All `PASS` (`0` failed, `0` errors across `76` executed tests) |
| `[42/125] test_independent_price_integrity` | `PASS (10 passed, 0 skipped, 0 failed, 0 errors in 0.46s)` |
| `[48/125] test_m15_1_deployment_safety` .. `[50/125] test_m15_1_whatsapp_reliability` | All `PASS` (`18` passed, `0` failed) |
| `[57/125] test_m26_10_package_validation` | `PASS (6 passed, 0 skipped, 0 failed, 0 errors in 3.24s)` |
| `[62/125] test_m30_1_checkout_security` .. `[65/125] test_m30_mock_e2e_matrix` | All `PASS` (`30` passed, `0` failed) |
| `[66/125] test_m31_2_checkout_and_secrets_hardening` | `PASS (5 passed, 0 skipped, 0 failed, 0 errors in 1.07s)` |
| `[67/125] test_m31_3_catalog_reconciliation` | `PASS (5 passed, 0 skipped, 0 failed, 0 errors in 0.53s)` |
| `[68/125] test_m31_4_sandbox_e2e_acceptance` | `PASS (3 passed, 0 skipped, 0 failed, 0 errors in 4.16s)` |
| `[89/125] test_packages_contract` | `PASS (3 passed, 0 skipped, 0 failed, 0 errors in 0.01s)` |
| `[109/125] test_ruijie_replenishment` | `PASS (24 passed, 0 skipped, 0 failed, 0 errors in 3.34s)` |
| `[118/125] test_voucher_crypto` | `PASS (7 passed, 0 skipped, 0 failed, 0 errors in 0.04s)` |
| `[120/125] test_voucher_fulfillment_service` | `PASS (8 passed, 0 skipped, 0 failed, 0 errors in 0.39s)` |
| `[124/125] test_whatsapp_direct_adapter` | `PASS (6 passed, 0 skipped, 0 failed, 0 errors in 0.20s)` |

---

## 5. Preserved Release Archive Integrity (`v0.31.0-rc1` through `v0.31.4-rc1`)

| Tag | Size (Bytes) | Verified Archive SHA-256 | Notes |
|---|---:|---|---|
| `v0.31.0-rc1` | `1,141,885` | `46F4D0A88A712C3B9AE8E62CFD1953ED319A0E4060F3A13FFCD0515DBA7285E0` | Preserved intact |
| `v0.31.1-rc1` | `1,150,020` | `7C4DE70707F11786B63363233623B84A196E28319854841BD16BEFE584B6D17E` | Preserved intact |
| `v0.31.2-rc1` | `1,154,185` | `64B13E6F80EF82411BD878AD402E3E95264B8185458FE817EC16F621F7C0C885` | Preserved intact |
| `v0.31.3-rc1` | `1,155,558` | `BAA975A0FE714306EA5B294E3FDBFC791FE27B98BE000098CE84E189DCB2CAF2` | Preserved intact |
| `v0.31.4-rc1` | `1,156,075` | `99A009C25FBDED1A59E7708E24363854EA7D15E8E916A0C73111105917056FA2` | Built `2026-12-01T10:08:03Z` (`217` files, `workspace_dirty=True`, `git_head=b1091f150a261cfbb805df72d301af8a1c8fb343`, `source_sha256=84309941788aaab1d50bed300840411c00dd6c49cc25074b3d06c2fc8638f649`) |
