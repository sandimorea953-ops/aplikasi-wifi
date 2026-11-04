# BICONNECT — DATABASE INTEGRITY & POSTGRESQL MIGRATION STATUS

**Version:** 1.0.0-PROD-DB  
**Date:** 2026-11-04  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Database Lead:** PostgreSQL Database Architect & DevOps Engineer  
**Baseline Git Commit:** [`3a00408`](file:///c:/Users/CYBORG/BiConnect)  

---

## 1. STORAGE ARCHITECTURE: PILOT VS PRODUCTION

* **Active Pilot Storage:** SQLite (`.private/customer_vault.sqlite`) with WAL mode (`journal_mode=WAL`), busy timeout (10s), and serialized write pooling.
* **Production Target:** PostgreSQL 17 Alpine on dedicated internal network (`biconnect-postgres`).
* **Migration Script:** [`backend/scripts/migrate_customer_vault_to_postgres.py`](file:///c:/Users/CYBORG/BiConnect/backend/scripts/migrate_customer_vault_to_postgres.py).
* **Parity Test Suite:** [`backend/tests/test_migration_schema_parity.py`](file:///c:/Users/CYBORG/BiConnect/backend/tests/test_migration_schema_parity.py) (4/4 PASS).

---

## 2. RECONCILED 8-TABLE APPLICATION SCHEMA

| # | Table Name | SQLite Primary Key | PostgreSQL Primary Key | Columns & Constraints | Purpose |
|---|---|---|---|---|---|
| **1** | `customer_orders` | `order_id` (TEXT) | `order_id` (VARCHAR 64) | 15 columns, index on `customer_phone` | Immutable order snapshots |
| **2** | `customer_vouchers` | `code` (TEXT) | `code` (VARCHAR 64) | 14 columns, FK to `customer_orders` | Issued hotspot credentials & MACs |
| **3** | `device_unbind_requests` | `request_id` (TEXT) | `request_id` (VARCHAR 64)| Includes `operator_id`, `verified_at` | Operator unbind ticket machine |
| **4** | `voucher_attempt_logs` | `id` (INTEGER AUTO) | `id` (SERIAL) | `phone`, `voucher_code`, `attempt_time` | Durable sliding-window rate limit |
| **5** | `voucher_concurrency_locks`| `voucher_code` (TEXT) | `voucher_code` (VARCHAR 64)| `locked_by`, `locked_at`, `expires_at` | Database-level lock with 30s TTL |
| **6** | `notification_preferences` | `customer_phone` (TEXT)| `customer_phone` (VARCHAR 32)| `low_quota_opt_in`, `expiry_opt_in` | **STOP NOTIF** / Opt-out preferences |
| **7** | `reminders_sent_ledger` | `reminder_key` (TEXT) | `reminder_key` (VARCHAR 128)| `voucher_code`, `reminder_type`, `sent_at`| Deduplication ledger (10% & H-1) |
| **8** | `customer_sessions` | `customer_phone` (TEXT)| `customer_phone` (VARCHAR 32)| `state`, `current_package`, `last_active`| Conversational session state |

---

## 3. ZERO DATA DELETION GUARANTEE

* The migration engine utilizes idempotent `ON CONFLICT (...) DO UPDATE` / `DO NOTHING` semantics.
* Customer notification preferences (`STOP NOTIF` opt-outs) are preserved without reset.
* Historical orders, vouchers, and active unbind tickets are preserved during transfer.
* The migration script supports `--dry-run` validation to verify source database integrity before executing network database writes.

