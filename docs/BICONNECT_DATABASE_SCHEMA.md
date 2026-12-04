# BICONNECT — DATABASE SCHEMA & PERSISTENCE ARCHITECTURE
## Master Data Dictionary & Migration Reference

---

## 1. Overview & Storage Engine

BiConnect uses SQLite in WAL (Write-Ahead Logging) mode with robust transaction locking as its primary persistence engine, with a proven migration path to PostgreSQL (`backend/scripts/migrate_customer_vault_to_postgres.py`).

- **Vault Path:** `/var/lib/biconnect/customer_vault.sqlite`
- **Pilot Path:** `/var/lib/biconnect/api-co-id-pilot.sqlite`
- **Driver:** Python `sqlite3` standard library with `busy_timeout=10000`, `foreign_keys=ON`, `synchronous=NORMAL`.
- **Encryption:** AES-256-GCM via `app.core.security.encrypt_secret` with secret keys loaded strictly from protected files or environment variables.

---

## 2. Alembic Migration History (0001 — 0014)

| Migration ID | Description | Key Changes |
| :--- | :--- | :--- |
| `0001` | Initial Schema | `customers`, `orders`, `vouchers`, `payments` tables with encrypted credential columns. |
| `0002` | QRIS Reservation | Persistent QRIS reservation IDs and verified payment event tracking. |
| `0003` | DOKU Simulator | DOKU payment simulator events and unique mock provisioning outbox entries. |
| `0004` | Outbox Foundation | Encrypted mock vouchers and mock-only credential delivery outbox (`outbox_messages`). |
| `0005` | Bot State Machine | Additive local bot tables (`bot_sessions`, `bot_messages`) for customer conversational flows. |
| `0006` | Recovery & Audit | Voucher session-only recovery mock and append-only request audit tables. |
| `0007` | Voucher-First Inventory | Voucher-first purchase architecture and encrypted inventory tracking. |
| `0008` | Inventory Ledger | Inventory reliability ledger with immutable allocation history. |
| `0009` | Multi-Device Limits | Explicit multi-device MOCK packages; zero fabricated cloud profile IDs. |
| `0010` | Catalog Separators | Normalized display separators for newly introduced catalog entries. |
| `0011` | Security Foundation | Offline-only coordination and durable security audit log foundations. |
| `0012` | Fenced Coordination | Offline audit integrity and fenced refresh coordination; zero real token leakage. |
| `0013` | Identity Foundations | Individual customer identity and encrypted fake-cache foundations. |
| `0014` | Telemetry & Monitoring | M7 MOCK telemetry, customer consent tracking, durable notifications, and network observations. |

---

## 3. Core Tables in `customer_vault.sqlite`

### 3.1 `customers`
Stores customer profile records identified by phone number.

```sql
CREATE TABLE customers (
    id TEXT PRIMARY KEY,
    phone_number TEXT NOT NULL UNIQUE,
    phone_masked TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX ix_customers_phone ON customers(phone_number);
```

### 3.2 `orders`
Canonical order tracking table.

```sql
CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    customer_phone TEXT NOT NULL,
    package_code TEXT NOT NULL,
    amount_idr INTEGER NOT NULL,
    status TEXT NOT NULL,          -- PENDING, PAID, FULFILLED, FAILED, EXPIRED
    payment_status TEXT NOT NULL,  -- UNPAID, PENDING, PAID, REFUNDED, FAILED
    payment_provider TEXT,         -- DOKU, MIDTRANS, MANUAL
    qris_reference TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    metadata_json TEXT
);
CREATE INDEX ix_orders_customer_phone ON orders(customer_phone);
CREATE INDEX ix_orders_status ON orders(status);
```

### 3.3 `vouchers`
Encrypted voucher storage with multi-device tracking.

```sql
CREATE TABLE vouchers (
    code_encrypted TEXT PRIMARY KEY,
    code_masked TEXT NOT NULL,
    order_id TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    package_code TEXT NOT NULL,
    quota_mb INTEGER NOT NULL,
    quota_remaining_mb INTEGER NOT NULL,
    duration_minutes INTEGER NOT NULL,
    max_devices INTEGER NOT NULL DEFAULT 1,
    bound_devices_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,          -- AVAILABLE, RESERVED, ISSUING, ISSUED, ACTIVE, FUP_ACTIVE, EXHAUSTED, EXPIRED, REVOKED, FAILED, UNKNOWN
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(order_id) REFERENCES orders(order_id)
);
CREATE INDEX ix_vouchers_order ON vouchers(order_id);
CREATE INDEX ix_vouchers_phone ON vouchers(customer_phone);
CREATE INDEX ix_vouchers_status ON vouchers(status);
```

### 3.4 `outbox_messages`
Transactional outbox pattern table ensuring reliable, idempotent notification delivery.

```sql
CREATE TABLE outbox_messages (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT UNIQUE,
    recipient_phone TEXT NOT NULL,
    message_type TEXT NOT NULL,    -- VOUCHER_ISSUED, PAYMENT_REMINDER, FUP_WARNING, EXPIRY_WARNING
    content_json TEXT NOT NULL,
    status TEXT NOT NULL,          -- PENDING, PROCESSING, SENT, FAILED, DEAD_LETTER
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    last_error TEXT
);
CREATE INDEX ix_outbox_pending ON outbox_messages(status, next_retry_at);
```

### 3.5 `worker_heartbeats`
Background worker health and telemetry ledger.

```sql
CREATE TABLE worker_heartbeats (
    worker_name TEXT PRIMARY KEY,
    status TEXT NOT NULL,          -- OK, DEGRADED, ERROR
    last_tick_epoch REAL NOT NULL,
    last_tick_at TEXT NOT NULL,
    last_stats_json TEXT,
    wa_mode TEXT,
    consecutive_errors INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
```

### 3.6 `unbind_tickets`
Customer self-service device unbinding tickets.

```sql
CREATE TABLE unbind_tickets (
    ticket_id TEXT PRIMARY KEY,
    customer_phone TEXT NOT NULL,
    voucher_code_masked TEXT NOT NULL,
    mac_to_unbind TEXT NOT NULL,
    status TEXT NOT NULL,          -- OPEN, IN_PROGRESS, COMPLETED, REJECTED
    operator_id TEXT,
    verification_code TEXT,
    reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX ix_unbind_phone ON unbind_tickets(customer_phone);
CREATE INDEX ix_unbind_status ON unbind_tickets(status);
```

### 3.7 `bot_sessions`
WhatsApp conversational state machine sessions.

```sql
CREATE TABLE bot_sessions (
    session_id TEXT PRIMARY KEY,
    customer_phone TEXT NOT NULL UNIQUE,
    current_state TEXT NOT NULL,   -- MAIN_MENU, SELECTING_PACKAGE, AWAITING_PAYMENT, VOUCHER_ACTIVE, RECOVERY_FLOW
    session_data_json TEXT,
    last_activity_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX ix_sessions_phone ON bot_sessions(customer_phone);
```

---

## 4. Tables in `api-co-id-pilot.sqlite`

### 4.1 `inbound_webhook_receipts`
Audit log and deduplication table for authentic WhatsApp webhooks.

```sql
CREATE TABLE inbound_webhook_receipts (
    receipt_id TEXT PRIMARY KEY,
    provider_message_id TEXT NOT NULL UNIQUE,
    sender_phone TEXT NOT NULL,
    message_type TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    hmac_verified INTEGER NOT NULL,
    received_at TEXT NOT NULL,
    processed_at TEXT
);
CREATE INDEX ix_inbound_provider_msg ON inbound_webhook_receipts(provider_message_id);
```

### 4.2 `outbound_delivery_receipts`
Separates provider acceptance from actual handset delivery status.

```sql
CREATE TABLE outbound_delivery_receipts (
    receipt_id TEXT PRIMARY KEY,
    outbox_id TEXT,
    provider_message_id TEXT NOT NULL,
    recipient_phone TEXT NOT NULL,
    acceptance_status TEXT NOT NULL,  -- ACCEPTED, REJECTED
    delivery_status TEXT NOT NULL,    -- UNKNOWN, SENT, DELIVERED, READ, FAILED
    provider_error_code TEXT,
    provider_error_desc TEXT,
    accepted_at TEXT NOT NULL,
    delivered_at TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX ix_outbound_delivery_provider_msg ON outbound_delivery_receipts(provider_message_id);
```

---

## 5. Security & Migration Guarantees

1. **Non-Destructive Migrations:** All migrations are strictly additive. Column drops or table renames require staged releases with backward-compatibility periods.
2. **Deterministic Foreign Key Cascades:** Referential integrity is enforced at SQLite engine startup via `PRAGMA foreign_keys = ON;`.
3. **Backup Integration:** All migrations run within transactional boundaries. Automatic pre-migration backup ensures zero data loss on failure.
