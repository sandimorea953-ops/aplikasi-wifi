# 08. DATABASE INTEGRITY REPORT — BICONNECT

**Date:** 2026-11-08  
**Scope:** Forensic audit, SQLite PRAGMA verification, and strict data isolation analysis.  
**Classification:** `[VERIFIED]`

---

## 1. Dual-Database Segregation Architecture

BiConnect maintains strict isolation between production and testing assets:
- **Protected Customer Database:** `.private/customer_vault.sqlite`
- **Sandbox Test Database:** `.private/sandbox_test_vault.sqlite`
- **Isolation Enforcement:** Controlled via `BICONNECT_VAULT_DB_PATH` environment variable. The Uvicorn testing server is forcibly bound to `sandbox_test_vault.sqlite`.

---

## 2. Integrity Verification (PRAGMA Audit)

An automated integrity verification was conducted using SQLite native PRAGMAs:

### Database 1: Protected Customer Database (`customer_vault.sqlite`)
- **Path:** `C:\Users\CYBORG\BiConnect\.private\customer_vault.sqlite`
- **File Size:** Exactly **`106,496 bytes`**
- **Last Modified Timestamp:** `11/7/2026 8:51:17 AM`
- **`PRAGMA integrity_check`:** `[('ok',)]` (100% Intact)
- **`PRAGMA foreign_key_check`:** `[]` (Zero foreign key violations)
- **Table Count & Rows:**
  - `customer_orders`: 34 rows (Historical customer records preserved)
  - `customer_vouchers`: 4 rows
  - `device_unbind_requests`: 2 rows
  - `reminders_sent_ledger`: 2 rows
  - `sqlite_sequence`: 1 row
  - `customer_sessions`: 0 rows
  - `notification_preferences`: 0 rows
  - `voucher_attempt_logs`: 0 rows
  - `voucher_concurrency_locks`: 0 rows
- **Verdict:** **PERFECTLY PRESERVED**. Not a single test record, synthetic voucher, or schema modification touched the production database.

### Database 2: Sandbox Test Database (`sandbox_test_vault.sqlite`)
- **Path:** `C:\Users\CYBORG\BiConnect\.private\sandbox_test_vault.sqlite`
- **File Size:** **`98,304 bytes`**
- **Last Modified Timestamp:** `11/7/2026 9:42:51 PM`
- **`PRAGMA integrity_check`:** `[('ok',)]` (100% Intact)
- **`PRAGMA foreign_key_check`:** `[]` (Zero foreign key violations)
- **Table Count & Rows:**
  - `customer_orders`: 9 rows (Sandbox test transactions)
  - `customer_vouchers`: 2 rows (`VC-2GB-61CA`, `VC-5GB-1819`)
  - `reminders_sent_ledger`: 2 rows
- **Verdict:** **HEALTHY & ISOLATED**. Houses all sandbox testing activity without cross-pollination.

---

## 3. Forensic Record of Sandbox Orders (`sandbox_test_vault.sqlite`)

| Order ID | Customer Phone | Package | Nominal | Order Status | Payment Status | Voucher Issued |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `ORD-SBX-922BE3C4` | `6281200008792` | 2 GB / 8 Jam | Rp6.000 | WAITING_PAYMENT | WAITING_CONFIRMATION | None |
| `ORD-SBX-D773FA62` | `6281200008792` | 2 GB / 8 Jam | Rp6.000 | WAITING_PAYMENT | WAITING_CONFIRMATION | None |
| `ORD-SEC-416400`   | `6281200009999` | 2 GB / 8 Jam | Rp6.000 | FULFILLMENT_MISMATCH | FAILED | None (Amount attack) |
| `ORD-SBX-97CCA774` | `6281200008792` | 2 GB / 8 Jam | Rp6.000 | WAITING_PAYMENT | WAITING_CONFIRMATION | None |
| `ORD-SBX-425BB1D4` | `6281200008792` | 2 GB / 8 Jam | Rp6.000 | WAITING_PAYMENT | WAITING_CONFIRMATION | None (DANA failed) |
| `ORD-SEC-9DD7DB`   | `6281200009999` | 2 GB / 8 Jam | Rp6.000 | FULFILLMENT_MISMATCH | FAILED | None (Amount attack) |
| `ORD-SBX-322546D3` | `6281200008792` | 5 GB / 1 Hari | Rp11.000| **FULFILLED** | **PAID** | **`VC-5GB-1819`** (Reconciled) |
| `ORD-SIM-20261108-C88F81` | `62895618314660` | 2 GB / 8 Jam | Rp6.000 | DRAFT | UNPAID | None |
| `ORD-SIM-20261108-67A155` | `62895618314660` | 2 GB / 8 Jam | Rp6.000 | FULFILLED | PAID | `VC-2GB-61CA` (Pre-fix simulation) |

---

## 4. Uniqueness & Concurrency Guarantees

1. **Unique Order Constraints:** Primary key `order_id` prevents duplicate order collisions.
2. **Unique Voucher Mapping:** Column `order_id` in `customer_vouchers` is unique; the store throws `IntegrityError` if any secondary voucher insertion is attempted for the same order.
3. **Database Concurrency:** WAL (Write-Ahead Logging) and thread-safe connection pooling are configured in `CustomerDataStore` to prevent lock contention between WhatsApp inbound webhooks and DOKU callbacks.
