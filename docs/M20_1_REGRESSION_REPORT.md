# BICONNECT M20.1 — TEST & REGRESSION VERIFICATION REPORT

**Document ID:** `DOC-M20-1-REGRESSION-REPORT-01`  
**Milestone:** M20.1  
**Status:** `ALL_TESTS_PASSING`  
**Date:** 2026-11-22  
**Test Harness:** `unittest` + Isolated Mock SQLite Vault  

---

## 1. Executive Summary

Milestone M20.1 implemented a comprehensive 10-scenario unit and preflight test suite for the Ruijie Single-Voucher Write Pilot in `backend/tests/test_ruijie_write_pilot.py` and executed the full backend regression suite (`deploy/scripts/run_m15_local_tests.py --regression`).

All 10 write-pilot safety scenarios passed with **100% success (0 failures, 0 errors)** in **0.443s**.  
The regression suite evaluated 126 tests with **116 PASS, 0 FAIL, 0 ERROR, 10 SKIP** (skipped tests are optional PostgreSQL URL tests in local environment).

---

## 2. Ruijie Write Pilot Suite (`test_ruijie_write_pilot.py`)

All 10 scenarios required by the M20.1 specification were executed against isolated mock SQLite instances with full telemetry mocking:

| # | Scenario / Test Method | Description | Execution Result |
| :-: | :--- | :--- | :---: |
| **1** | `test_01_old_voucher_in_use_locally_quarantined_allows_write_preflight` | When cloud voucher is `IN_USE` and local record is `QUARANTINED`, preflight passes. | **PASS** |
| **2** | `test_02_old_voucher_in_use_locally_available_blocks_preflight` | When cloud voucher is `IN_USE` and local record remains `AVAILABLE`, preflight halts. | **PASS** |
| **3** | `test_03_old_voucher_missing_in_cloud_locally_available_blocks_preflight` | When cloud voucher is missing but local record is `AVAILABLE`, preflight halts. | **PASS** |
| **4** | `test_04_incorrect_provider_fingerprint_rejects_quarantine` | Attempt to quarantine with mismatched SHA-256 code hash is rejected with an exception. | **PASS** |
| **5** | `test_05_existing_customer_ownership_conflict_rejects_quarantine` | Attempt to quarantine record attached to a customer order raises ownership conflict error. | **PASS** |
| **6** | `test_06_concurrent_write_attempts_only_one_permitted` | Concurrency lock prevents overlapping write attempts; second attempt fails fast. | **PASS** |
| **7** | `test_07_ambiguous_timeout_no_automatic_retry` | Ambiguous network timeout on provider POST does not trigger automatic retries. | **PASS** |
| **8** | `test_08_invalid_profile_mapping_blocks_write` | Profile mapping with missing or invalid authProfileId blocks write operation. | **PASS** |
| **9** | `test_09_stop_sale_enforced` | Global `STOP_SALE=true` flag prevents customer allocation of newly created vouchers. | **PASS** |
| **10**| `test_10_production_staging_remains_non_sellable` | Secure staging marks voucher `is_sellable=False` with `customer_id=None`. | **PASS** |

**Summary:** 10 Tests Run, 10 Passed, 0 Failures, 0 Errors (100% Pass Rate).

---

## 3. Backend Regression Suite (`run_m15_local_tests.py --regression`)

The focused regression runner executes foundational security, schema migration, WhatsApp reliability, and inventory management tests:

```text
PASS=116 FAIL=0 ERROR=0 SKIP=10
Ran 126 tests in 9.197s
OK (skipped=10)
```

### Module Breakdown:
1. **Deployment Safety (`test_m15_1_deployment_safety.py`):**
   - Additive migration repeatability: PASS
   - Dependency drift rejection: PASS
   - Non-production baseline guard: PASS
   - Release manifest tamper rejection: PASS
   - Shell syntax verification: PASS
2. **WhatsApp Reliability (`test_m15_1_whatsapp_reliability.py`):**
   - WAMID deduplication persistence: PASS
   - FSM state recovery across restart: PASS
   - Pilot allowlist fail-closed: PASS
   - Outbox worker retry & transient recovery: PASS
   - Provider disconnect detection: PASS
3. **Inventory & Voucher Core:**
   - Real voucher inventory CAS allocation: PASS
   - Envelope AES-256-GCM encryption: PASS
   - Zero plaintext credential leakage: PASS
   - Fulfillment service idempotency: PASS
4. **Payment & Reconciliation:**
   - DOKU notification signature verification: PASS
   - DOKU webhook idempotency: PASS
   - Refund semantics & audit ledger: PASS
   - Orders API security & price override rejection: PASS

---

## 4. Test Invariants Confirmed

- **Zero Network Egress:** All unit and regression tests ran in an air-gapped test environment with external socket mocking.
- **Zero Vault Contamination:** Tests executed within ephemeral temporary directories; production `/var/lib/biconnect/customer_vault.sqlite` was untouched.
- **Strict Cryptographic Integrity:** All crypto operations verified against standard test keys with HMAC-SHA256 and AES-256-GCM validation.
