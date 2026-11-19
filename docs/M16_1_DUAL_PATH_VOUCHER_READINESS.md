# BICONNECT M16.1 — DUAL-PATH VOUCHER READINESS REPORT

**Status Classification:** `M16_1_DUAL_PATH_VOUCHER_READINESS_VERIFIED`  
**Secondary Status:** `PATH_A_READINESS_VERIFIED_OFFLINE` | `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED`  
**Active Production Baseline:** `v2026.11.19-m15.5-20261119T040306Z-f8fb279e88`  
**Hardware & Gateway Context:** Ruijie Reyee `EG310GH-P-E` (ReyeeOS `2.430.1.2128`), Network Group `8141116` (`BiConnect`), Region `Asia/Jakarta`  
**Official Vendor Support Ticket:** `CS261024-0020` (Ruijie Technical Support Engineer Kyrie, official replies dated November 10, 2026)  
**Safety Boundaries Maintained:** Strict Read-Only (`BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`, `BICONNECT_STOP_SALE_ENABLED=true`). Zero live voucher creation on live APs, zero network mutation, zero device disconnections. All credential secrets sanitized/redacted (`***REDACTED***`).

---

## 1. Executive Summary & Dual-Path Architecture

### 1.1 Correction of M16 Conclusion
In milestone M16, an audit of Ruijie OAuth Error Code 5 (`You do not have permission to perform this operation`) confirmed that the local BiConnect Open API client implementation strictly complies with the Ruijie Cloud Open API Reference Manual V2.0.3. Under ticket `CS261024-0020`, Ruijie Support Engineer Kyrie confirmed that request formatting is correct and that the initial access token request requires no extra query token. Kyrie also explained the platform tenant boundary rule:
> *"Open API credentials applied for by Account A can only access cloud devices belonging to Account A."*

**Correction:** While cross-account ownership mismatch between the applicant account and Network Group `8141116` is a strong explanatory hypothesis, it remains an **UNCONFIRMED VENDOR HYPOTHESIS** (`RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED`) until Ruijie Support or the operator verifies the actual tenant registry in Ruijie Cloud. In accordance with zero-probe repetition directives, no further redundant OAuth probes returning Code 5 were conducted.

### 1.2 Dual-Path Strategy
To ensure project resilience without waiting indefinitely for vendor ticket resolution, BiConnect operates a **Dual-Path Voucher Architecture**:

```
+-----------------------------------------------------------------------------------+
|                           BICONNECT DUAL-PATH ARCHITECTURE                        |
+-----------------------------------------------------------------------------------+
                                          |
            +-----------------------------+-----------------------------+
            |                                                           |
            v                                                           v
  [PATH A: PRE-PROVISIONED INVENTORY]                   [PATH B: RUIJIE OPEN API (REAL-TIME)]
  - Local Encrypted Vault (AES-256-GCM)                 - Direct Open API REST Integration
  - Pre-provisioned vouchers via Cloud Web GUI          - OAuth 2.0 token flow (/service/api/oauth20)
  - Batch import (CSV, TSV, JSON, CLI, PowerShell)      - Dynamic on-demand voucher minting
  - Atomic reservation & CAS state machine              - Live device telemetry & kicking
  - Offline independence from Cloud API status          - Blocked externally: CS261024-0020 (Code 5)
  - STATUS: READINESS_VERIFIED_OFFLINE                  - STATUS: RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED
```

- **Path A (Pre-Provisioned Encrypted Inventory):** Operates independently of real-time Ruijie Cloud API availability. The operator batches vouchers generated via the Ruijie Reyee Cloud Web Management portal, exports them, and imports them into BiConnect's local encrypted inventory (`customer_vault.sqlite`). The customer journey (WhatsApp bot -> catalog -> DOKU payment -> delivery) draws seamlessly from this verified inventory.
- **Path B (Ruijie Open API Integration):** Fully preserved and maintained in codebase (`backend/app/integrations/ruijie_open_api/`). Ready for immediate activation once Ruijie Support confirms credential binding under ticket `CS261024-0020`.

### 1.3 Strict Commercial Claim Boundary
> [!IMPORTANT]
> **Commercial Claim Boundary:** Milestone M16.1 certifies that Path A is **`READINESS_VERIFIED_OFFLINE`**. Path A must **NOT** be claimed as commercially operational or open for public sale until live merchant payment (DOKU live credentials), physical voucher batch import, and live customer WhatsApp delivery are verified end-to-end. `BICONNECT_STOP_SALE_ENABLED=true` remains enforced.

---

## 2. Comprehensive Audit of the 15 Dual-Path Voucher Requirements

Each of the 15 dual-path voucher capabilities was audited, hardened, and verified with dedicated automated test coverage.

### Requirement 1: Audit Pre-Provisioned Encrypted Voucher Inventory Workflow
- **Storage Architecture:** Dedicated `real_voucher_inventory` table within `customer_vault.sqlite`.
- **Encryption at Rest:** Vouchers are encrypted using authenticated **AES-256-GCM** with a 12-byte initialization vector (`enc:v2:<nonce_b64>:<tag_b64>:<ciphertext_b64>`). Plaintext voucher codes never touch the database disk.
- **Searchable Indexing:** Vouchers are indexed via deterministic **HMAC-SHA256** fingerprints (`code_hash`) keyed with `BICONNECT_VOUCHER_ENCRYPTION_KEY` or `BICONNECT_VAULT_SECRET`. This prevents plaintext leakage while allowing $O(1)$ duplicate lookups.
- **Verification Evidence:** `test_01_encrypted_inventory_workflow` verified that raw voucher codes like `RJ-1HARI-5GB-TEST01` are never stored in plaintext and that direct database queries only expose authenticated ciphertexts and hashes.

### Requirement 2: Secure Import of Ruijie Voucher Exports
- **Format Flexibility:** Supports standard Ruijie Cloud CSV exports, tab-separated (TSV), and JSON structured payloads.
- **Column Normalization:** Robust column alias mapping handles English and Indonesian headers:
  - Voucher Code: `No Voucher`, `No. Voucher`, `Voucher Code`, `Voucher`, `Code`, `PIN`, `Username`, `Account`
  - Package Code: `Paket`, `Package`, `Profile`, `User Group`, `Group`, `Tier`
  - Hotspot Password: `Kata Sandi`, `Password`, `Pass`, `Secret`
  - Quota / Duration: `Kuota (MB)`, `Quota`, `Durasi (menit)`, `Duration`
- **Import Tooling:**
  - Automated PowerShell Script: `backend/scripts/import_ruijie_vouchers.ps1`
  - Interactive Python CLI: `backend/scripts/inventory_cli.py`
  - In-code Parser & Preflight: `parse_ruijie_csv_export()`, `preflight_ruijie_export()`
- **Verification Evidence:** `test_02_secure_import_csv_tsv_json` verified error-free import across CSV, TSV, and JSON formats.

### Requirement 3: Canonical Eight-Package Mapping
- **Catalog Alignment:** All imports are validated against the 8 canonical BiConnect packages defined in `backend/app/domain/packages.py`:
  1. `8JAM_2GB` (Rp 5.000 | 2.048 MB | 480 min | User Group: 430320)
  2. `1HARI_5GB` (Rp 10.000 | 5.120 MB | 1.440 min | User Group: 430319)
  3. `3HARI_12GB` (Rp 25.000 | 12.288 MB | 4.320 min | User Group: 430318)
  4. `7HARI_25GB` (Rp 40.000 | 25.600 MB | 10.080 min | User Group: 430317)
  5. `14HARI_50GB` (Rp 65.000 | 51.200 MB | 20.160 min | User Group: 430316)
  6. `30HARI_80GB` (Rp 100.000 | 81.920 MB | 43.200 min | User Group: 430305)
  7. `30HARI_140GB_2HP` (Rp 160.000 | 143.360 MB | 43.200 min | 2 Devices | Mock-Only)
  8. `30HARI_190GB_3HP` (Rp 220.000 | 194.560 MB | 43.200 min | 3 Devices | Mock-Only)
- **Strict Boundary Guard:** Packages `30HARI_140GB_2HP` and `30HARI_190GB_3HP` are marked `mock_only=True` because Ruijie Cloud ReyeeOS profiles cannot bind multiple MACs per voucher code natively without custom AAA script controllers. Any attempt to import real vouchers for these mock-only packages is strictly rejected at the validation layer with a `ValueError`.
- **Verification Evidence:** `test_03_canonical_eight_package_mapping` verified clean acceptance of canonical single-device packages and strict rejection of mock-only packages.

### Requirement 4: Duplicate Voucher Prevention
- **Intra-Batch Deduplication:** `preflight_ruijie_export()` checks for repeated voucher codes within the same import file before executing database writes.
- **Database Vault Uniqueness:** Enforced via `UNIQUE(code_hash)` constraint on `real_voucher_inventory`.
- **Graceful Handling:** Duplicate rows are skipped without failing the entire batch; the import result explicitly reports `duplicate_count` and `error_count`.
- **Verification Evidence:** `test_04_duplicate_voucher_prevention` verified that duplicate imports are safely trapped and recorded in the audit log.

### Requirement 5: Atomic Stock Reservation
- **Concurrency Control:** Utilizes SQLite Compare-And-Swap (CAS) state transition logic (`UPDATE real_voucher_inventory SET status='RESERVED', assigned_order_id=?, reserved_at=? WHERE inventory_id=? AND status='AVAILABLE'`).
- **Isolation:** Multiple concurrent buyer sessions cannot be allocated the same voucher code.
- **Audit Ledger:** Every reservation records a timestamped immutable record in `inventory_audit_ledger` with `action='RESERVE'`, `before_status='AVAILABLE'`, and `after_status='RESERVED'`.
- **Verification Evidence:** `test_05_atomic_stock_reservation` verified single-winner atomic locking under contention.

### Requirement 6: Exactly-Once Fulfillment Idempotency
- **Per-Order Lock:** A customer order can be fulfilled at most once (`ONE_PAYMENT_ONE_VOUCHER`).
- **Idempotency Guarantee:** If a webhook replay or duplicate notification occurs for an already fulfilled order, `VoucherFulfillmentService.fulfill_order()` returns the existing voucher snapshot with `is_new=False` and `status='ALREADY_FULFILLED'`. Zero additional inventory items are deducted.
- **Verification Evidence:** `test_06_exactly_once_fulfillment_idempotency` verified that consecutive fulfillment requests for the same order return identical credentials without depleting remaining stock.

### Requirement 7: Stock Availability Check Before Checkout
- **Pre-Payment Guard:** Engineered into `CustomerSessionRouter._initiate_doku_checkout_payment()`. Before issuing a DOKU payment URL or taking customer money, BiConnect checks `store.get_available_inventory_count(order.package_code) > 0`.
- **Customer Protection:** If stock is zero, checkout is blocked immediately. The bot responds with an honest notification (`OUT_OF_STOCK_REPLY`):
  > *"⚠️ Maaf, stok voucher untuk paket [Nama Paket] sedang habis. Silakan pilih paket lain dari katalog atau hubungi customer service kami."*
- **Verification Evidence:** `test_07_stock_availability_check_before_checkout` verified that payment links are never generated when inventory is exhausted.

### Requirement 8: Stock Release After Payment Expiry and Cancellation
- **Automatic Order Status Sync:** In `CustomerDataStore.save_order()`, when an order transitions to `OrderStatus.CANCELLED` or payment becomes `EXPIRED`/`FAILED`, BiConnect automatically triggers `release_reservation_for_order(order_id)`.
- **State Restoration:** The voucher status transitions from `RESERVED` back to `AVAILABLE`, clearing `assigned_order_id` and appending a `RELEASE` event to `inventory_audit_ledger`.
- **Background Stale Sweeper:** `CustomerDataStore.release_stale_reserved_inventory(ttl_seconds=1800.0)` automatically unlocks reservations older than 30 minutes where payment was abandoned.
- **Verification Evidence:** `test_08_stock_release_after_payment_expiry_and_cancellation` verified both explicit order cancellation release and background time-to-live sweeps.

### Requirement 9: Low-Stock and Out-Of-Stock Alerts
- **Proactive Monitoring:** `RuijieStockMonitor` polls inventory counts against configurable thresholds (`BICONNECT_M7_STOCK_ALERT_THRESHOLD`, default 2).
- **Alert Taxonomy:**
  - `ALERT_STOCK_UNAVAILABLE`: Triggered when sellable stock drops to 0 for a catalog-ready package.
  - `ALERT_LOW_INVENTORY`: Triggered when available count is greater than 0 but less than or equal to the threshold.
- **Operator Visibility:** Alerts surface in admin telemetry, `/health` endpoints, and WhatsApp administrative reports.
- **Verification Evidence:** `test_09_low_stock_and_out_of_stock_alerts` verified threshold alerting under simulated stock depletion.

### Requirement 10: Voucher Ownership Binding
- **Strict Data Isolation:** Vouchers are bound strictly to the purchasing customer's E.164 phone number and unique `order_id` in `CustomerDataStore`.
- **Access Boundary:** Customer queries (`/status`, `Voucher Aktif`) strictly query by verified recipient phone number. A customer cannot view or query vouchers belonging to another customer.
- **Verification Evidence:** `test_10_voucher_ownership_binding` verified that Customer B receives zero results when querying Customer A's active vouchers.

### Requirement 11: Encrypted Credential Delivery Preparation
- **End-to-End Masking:** In application logs, administrative tables, and debug traces, voucher codes are masked (e.g. `RJ-***-99`, `VC-***-ABCD`) using `mask_voucher_code()`.
- **Late Decryption:** AES-256-GCM ciphertexts are decrypted exclusively in volatile memory at the exact microsecond when building the customer WhatsApp message.
- **Verification Evidence:** `test_11_credential_delivery_masking_and_decryption` verified correct masking patterns and authenticated decryption fidelity.

### Requirement 12: Admin Inventory Management and Reporting
- **Multi-Package Visibility:** `CustomerDataStore.get_inventory_summary()` aggregates stock across all 8 canonical packages with breakdowns by status: `AVAILABLE`, `RESERVED`, `ASSIGNED`, `INVALID`.
- **CLI & Script Tools:** Operators can inspect stock using `inventory_cli.py summary`, check masked inventory using `check_inventory_masked.ps1`, or query stock via WhatsApp admin command `/stok`.
- **Verification Evidence:** `test_12_admin_inventory_reporting` verified accurate multidimensional summary reporting across all packages.

### Requirement 13: Voucher Expiry and Activation Limitations
- **ReyeeOS Operational Reality:** On Ruijie Reyee gateway devices (`EG310GH-P-E`), pre-generated vouchers do **not** start their duration countdown at the moment of BiConnect sale. The validity duration (e.g., 8 hours, 1 day, 7 days) starts **exclusively upon first captive portal login/authentication** on the local Wi-Fi SSID.
- **State Machine Integrity:** The 11-state machine (`VoucherLifecycleState`) enforces legal transitions: `AVAILABLE` -> `RESERVED` -> `ISSUING` -> `ISSUED` -> `ACTIVE` -> `FUP_ACTIVE` -> `EXHAUSTED` / `EXPIRED`. Illegal state jumps (e.g. `EXPIRED` -> `AVAILABLE`) are strictly prevented.
- **Verification Evidence:** `test_13_voucher_expiry_and_activation_limitations` verified state machine transition rules.

### Requirement 14: Safe Reconciliation for Unknown Voucher Validity
- **Graceful Fault Tolerance:** `VoucherLifecycleState.UNKNOWN` is explicitly supported in domain models and reconciliation routines.
- **No Guessing Policy:** If a network timeout, gateway reboot, or provider ambiguity occurs during a lifecycle probe, the voucher status is marked `UNKNOWN` rather than guessing or prematurely revoking customer access.
- **Verification Evidence:** `test_14_safe_reconciliation_unknown_state` verified that `UNKNOWN` transitions are safe and validated.

### Requirement 15: Truthful Display of Live Quota & Devices (Never Fabricated)
- **Elimination of Mock Fabrication:** Previous mock routines generated fake MAC addresses (`00:1A:2B:3C:XX:XX`) and arbitrary quota multipliers (`quota * 0.95`).
- **Truth in Advertising:** `VoucherSnapshot.from_order()` was hardened. Newly issued vouchers now initialize with 100% full quota remaining (`quota_remaining_mb = order.quota_mb`) and an empty device binding list (`bound_devices = []`).
- **Customer Status Text:** When a user checks their device list before connecting, the bot truthfully reports:
  > *"Belum ada perangkat (MAC) yang terikat. Hubungkan HP Anda ke Wi-Fi BiConnect untuk mengaktifkan voucher."*
- **Verification Evidence:** `test_15_no_fabrication_of_live_quota_or_devices` verified that no fabricated MAC addresses appear in customer replies.

---

## 3. Automated Verification & Test Results

The dual-path voucher implementation was verified with comprehensive automated test suites.

### 3.1 Focused Dual-Path Test Modules
| Test Suite Module | Test Description | Tests Evaluated | Pass | Fail | Error | Execution Time |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `test_m16_1_dual_path_voucher_readiness.py` | 15 Dual-Path Voucher Requirements Verification | 15 | **15** | 0 | 0 | 1.08s |
| `test_real_voucher_inventory.py` | Inventory Import, CAS Reservation, & Hash Indexing | 12 | **12** | 0 | 0 | 0.85s |
| `test_voucher_fulfillment_service.py` | Voucher Fulfillment Service & Idempotent Delivery | 8 | **8** | 0 | 0 | 0.42s |
| `test_repurchase_flow.py` | Customer Re-purchase & Multi-Order History | 4 | **4** | 0 | 0 | 0.18s |
| `test_complete_business_e2e_acceptance.py` | Full Business Workflow (Catalog -> Order -> Fulfill) | 1 | **1** | 0 | 0 | 0.14s |
| `test_ruijie_oauth_hardening.py` | Ruijie OAuth Contract & Capability Verification | 8 | **8** | 0 | 0 | 0.05s |
| `test_meta_whatsapp_e2e.py` | Full 12-Services WhatsApp Conversation Journey | 1 | **1** | 0 | 0 | 0.20s |
| **Total Focused Dual-Path Tests** | **All Core Voucher & Integration Tests** | **49** | **49** | **0** | **0** | **2.92s** |

### 3.2 Full Repository Audited Test Suite Runner (`scratch/run_all_audited_tests.py`)
Execution across all 99 test modules in `backend/tests/`:
- **Total Tests Evaluated:** 1,141
- **Total Tests Executed:** 919
- **Total Tests Passed:** **919 (100% Pass Rate)**
- **Total Tests Failed:** **0**
- **Total Tests Errored:** **0**
- **Total Tests Skipped:** 222 (220 optional PostgreSQL database tests skipped due to unconfigured remote Postgres URL; 2 Windows symlink tests safely skipped)

---

## 4. Remediation & Code Changes Summary

| File | Change Description | Purpose |
| :--- | :--- | :--- |
| `backend/app/domain/customer_store.py` | Added `release_reservation_for_order(order_id, reason)` and auto-release hook in `save_order()` for cancelled/expired orders. | Prevents inventory leakage when customers abandon checkout. |
| `backend/app/services/customer_router.py` | Added pre-checkout inventory check in `_initiate_doku_checkout_payment()`. | Rejects checkout with honest message if stock is 0; never takes money without stock. |
| `backend/app/domain/order_snapshot.py` | Sanitized `VoucherSnapshot.from_order()`: removed fabricated random MACs and fake 95% quota multiplier. | Truthful representation: newly issued vouchers show 100% quota and 0 bound devices until login. |
| `backend/app/services/network_controller/capabilities.py` | Updated capability details from confirmed account mismatch to `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED`. | Accurate vendor status reflecting support ticket CS261024-0020. |
| `docs/BICONNECT_BLOCKER_REGISTER.md` | Updated BLK-02 status to `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED` and clarified account mismatch hypothesis. | Truthful documentation alignment. |
| `docs/BICONNECT_MASTER_PROGRESS.json` | Updated WS02-T01 and WS14-T02 blocker status to `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED`. | Project tracker alignment. |
| `backend/tests/test_m16_1_dual_path_voucher_readiness.py` | Created comprehensive 15-requirement automated test suite. | Regression prevention and verifiable evidence. |

---

## 5. Remaining External Blockers & Next Actions

| Blocker ID | Classification | Current State | Dependent Milestones | Required Next Action |
| :--- | :--- | :--- | :--- | :--- |
| **BLK-01** | `META_ACCOUNT_LOCKED` | Meta Error 131031 (Business Account Locked). Outbound live delivery unverified. | WhatsApp Live Customer Bot | Operator resolving via Meta Business Support Home. Production remains in safe mock mode. |
| **BLK-02** | `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED` | OAuth Error Code 5 under Ruijie ticket `CS261024-0020`. Tokenless request verified; account ownership mismatch unconfirmed hypothesis. | Path B Live Dynamic Minting | Awaiting Ruijie Support verification under ticket CS261024-0020. Zero redundant probes. |
| **BLK-03** | `DOKU_MERCHANT_PRODUCTION_PENDING` | DOKU sandbox verified (HTTP 200 / valid checkout URL). Production merchant credentials pending. | Public Commercial Sales | Complete DOKU merchant production activation when WhatsApp & Ruijie are live. |

### Operational Recommendation for Path A Live Pilot:
1. Operator creates a batch of test vouchers (e.g., 5 vouchers per package) in the Ruijie Cloud Web portal under Network Group `8141116`.
2. Operator exports the batch to CSV and imports via `backend/scripts/import_ruijie_vouchers.ps1`.
3. BiConnect securely stores vouchers in `real_voucher_inventory`.
4. Once Meta unlocks the WhatsApp business account (BLK-01), the operator executes a controlled live pilot using pre-provisioned vouchers.
