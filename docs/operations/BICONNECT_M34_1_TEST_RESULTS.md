# BICONNECT M34.1 — AUTOMATED TEST & REGRESSION VERIFICATION RESULTS

**Generated:** 2026-12-02  
**Milestone:** M34.1  
**Post-Final-Edit Execution Totals:** **100% PASS across executed tests (`0` failures, `0` errors)**

---

## 1. Suite Execution Summary

| Test Suite / Command | Modules / Suites | Discovered | Executed | Passed | Failed | Errors | Skipped | Elapsed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Full Backend Regression (`python backend/scripts/run_all_backend_tests.py`)** | `134` | `1645` | `1422` | **`1422`** | `0` | `0` | `223` (PostgreSQL companion skips) | `425.49s` |
| **Node Direct Adapter (`node --experimental-strip-types --test tests/*.test.ts`)** | `9` files | `41` | `41` | **`41`** | `0` | `0` | `0` | `768.47ms` |

---

## 2. Section 10 Coverage Matrix (All Executed Checks Passing Post-Final-Edit)

| Required Verification Domain | Test Cases Executed | Observed Result |
|---|---|---|
| **Baileys Node Adapter Tests** | `baileys_guard.test.ts`, `m30_4_dry_run.test.ts`, `m32_1_corrected_roles_guard.test.ts`, `m34_baileys_post_pairing_catalog.test.ts`, `m34_1_preflight_and_pilot.test.ts` | **`41 / 41 PASS`** |
| **Wrong-Account Rejection** | `test_01_correct_pairing_wrong_number_rejection_and_ten_package_load` + Node `handleConnectionUpdate` mismatch test | **PASS** (`REJECTED_WRONG_NUMBER`, `UNAUTHORIZED_SENDER_IDENTITY`) |
| **QR Pairing State-Machine** | `M34.1 Pairing State Machine & Pilot Budget Lock` (`503 EMERGENCY_STOP_ACTIVE` -> `QR_PAIRING_ISSUED` -> `PAIRING_REQUIRED`) | **PASS** |
| **Catalog Auto-Init & Failure Preservation** | `test_01`, `test_04` in `test_m34_baileys_post_pairing_catalog` + `test_02_catalog_init_failure_preserves_paired_session_safely` | **PASS** |
| **Ten-Product Parity (`BOT_30HARI_150GB_1HP = 135000`)** | `test_m33_meta_catalog` `[ 75/134]` (`8/8 PASS`), `test_m33_1_interactive_catalog_e2e` `[ 74/134]` (`4/4 PASS`), `test_01` M34 (`10/10`) | **PASS** |
| **Session & Restart Recovery** | `test_03_restart_recovery_reconnection_budget_persistence_and_outbound_gates` (`m34` `[ 77/134]` `4/4 PASS`) | **PASS** |
| **Inbound Deduplication** | `test_02` M34, `test_02` M33.1, `test_api_co_id_webhook_capture`, `m32_inbound_and_pilot_auth.test.ts` | **PASS** |
| **Outbound Budget & Historical Immunity** | `PILOT-M34-1-CATALOG-001` max 2-reply atomic lock, 10-min expiry lock, `TRIAL-M30-4*` & `PILOT-M32*` rejection (`test_03` `[ 76/134]`, Node store tests) | **PASS** |
| **Emergency Stop & Provider Isolation** | `.private/api-co-id-pilot.stop` enforcement + `WHATSAPP_PROVIDER=baileys` + `GET /health/whatsapp` + `GET /health/whatsapp/catalog` (`test_04` `[ 76/134]` `4/4 PASS`) | **PASS** |
| **Checkout Safety (`STOP_SALE=true`, Server Pricing)** | `test_02` M34 (tampered `100` IDR ignored -> server `135000`), `test_03` M33.1 (`STOP_SALE_BYPASS_FORBIDDEN_IN_PRODUCTION`), `test_voucher_purchase` | **PASS** |
