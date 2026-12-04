# 09. Database Architecture & Schema Engineering

## 1. Storage Layers & Isolation Boundary
BiConnect employs a strict two-tier database architecture:
1. **Production Customer Vault (`.private/customer_vault.sqlite`):**
   - Authoritative production data storage for live orders, customer vouchers, unbind requests, and notification preferences.
   - Size: 106,496 bytes.
   - Protected by software safety guards (`clear_all()` is permanently blocked on this file).
2. **Sandbox Vault (`.private/sandbox_test_vault.sqlite`):**
   - Completely isolated database for DOKU sandbox payments, simulator orders, and automated verification runs.

---

## 2. Table Schemas & Foreign Key Relationships

### `customer_orders`
- `order_id TEXT PRIMARY KEY`: Canonical order identifier (e.g. `ORD-SBX-20261108-E77BCC`).
- `customer_phone TEXT NOT NULL`: E.164 formatted phone number.
- `package_code TEXT NOT NULL`: Foreign identifier matching canonical catalog.
- `quota_mb INTEGER NOT NULL`: Snapshot quota in megabytes.
- `quota_bytes INTEGER NOT NULL`: Snapshot quota in bytes.
- `duration_minutes INTEGER NOT NULL`: Snapshot duration.
- `duration_seconds INTEGER NOT NULL`: Snapshot duration in seconds.
- `price_idr INTEGER NOT NULL`: Exact price in Rupiah.
- `max_devices INTEGER NOT NULL`: Allowed concurrent devices.
- `speed_mbps INTEGER NOT NULL`: Bandwidth limit.
- `ruijie_profile_id TEXT`: Associated vendor profile.
- `payment_status TEXT NOT NULL`: `WAITING_PAYMENT`, `PAID`, `FAILED`, `EXPIRED`.
- `order_status TEXT NOT NULL`: `DRAFT`, `CONFIRMED`, `WAITING_PAYMENT`, `FULFILLED`, `CANCELLED`.
- `created_at TEXT NOT NULL`: ISO 8601 UTC timestamp.
- `payment_method TEXT`: `QRIS`, `BRI_VA`, `BJB_VA`, etc.
- `va_number TEXT`: Virtual account number if applicable.
- `payment_reference TEXT`: DOKU invoice number (e.g. `INV-ORD-SBX-...`).
- `payment_expired_at TEXT`: Expiration deadline.
- `payment_url TEXT`: Official DOKU checkout URL.

### `customer_vouchers`
- `code TEXT PRIMARY KEY`: Voucher code (e.g. `VC-5GB-1BD6`).
- `order_id TEXT NOT NULL`: References `customer_orders(order_id)`.
- `customer_phone TEXT NOT NULL`: Customer E.164 phone number.
- `package_code TEXT NOT NULL`: Associated package.
- `quota_mb INTEGER NOT NULL`: Total quota in MB.
- `quota_bytes INTEGER NOT NULL`: Total quota in bytes.
- `duration_minutes INTEGER NOT NULL`: Duration in minutes.
- `duration_seconds INTEGER NOT NULL`: Duration in seconds.
- `max_devices INTEGER NOT NULL`: Device limit.
- `expires_at_iso TEXT NOT NULL`: Formatted expiration timestamp in WIB (`DD-MM-YYYY HH:MM WIB`).
- `quota_remaining_mb INTEGER NOT NULL`: Remaining quota.
- `bound_devices TEXT NOT NULL`: JSON array of bound MAC addresses.
- `status TEXT NOT NULL`: `ACTIVE`, `EXHAUSTED`, `EXPIRED`, `QUEUED`.
- `created_at TEXT NOT NULL`: ISO 8601 UTC timestamp.
- `hotspot_password TEXT`: 6-character cryptographically secure password.

### `voucher_renewal_queue`
- `queue_id TEXT PRIMARY KEY`: Unique renewal queue entry ID (`RNW-...`).
- `order_id TEXT NOT NULL UNIQUE`: References `customer_orders(order_id)`.
- `customer_phone TEXT NOT NULL`: Customer phone number.
- `package_code TEXT NOT NULL`: Package to be activated.
- `voucher_code TEXT NOT NULL`: Associated voucher.
- `status TEXT NOT NULL`: `QUEUED`, `ACTIVATED`, `CANCELLED`.
- `queued_at TEXT NOT NULL`: Enqueue timestamp.
- `activated_at TEXT`: Timestamp when queued voucher was promoted to active.

### `notification_outbox`
- `outbox_id TEXT PRIMARY KEY`: Outbox tracking ID (`NOX-...`).
- `customer_phone TEXT NOT NULL`: Target recipient.
- `notification_type TEXT NOT NULL`: `VOUCHER_ISSUED`, `PAYMENT_SUCCESS`, etc.
- `payload_json TEXT NOT NULL`: Serialized notification data.
- `status TEXT NOT NULL`: `PENDING`, `SENT`, `FAILED`.
- `retry_count INTEGER NOT NULL DEFAULT 0`: Retries attempted.
- `created_at TEXT NOT NULL`: Enqueue timestamp.
- `sent_at TEXT`: Delivery confirmation timestamp.
- `last_error TEXT`: Error diagnostic if failed.

### `device_unbind_requests`
- `request_id TEXT PRIMARY KEY`: Unbind request ID.
- `customer_phone TEXT NOT NULL`: Customer phone.
- `voucher_code TEXT NOT NULL`: Voucher targeted for unbind.
- `mac_address TEXT NOT NULL`: MAC address to remove.
- `action_token TEXT NOT NULL`: Verification token.
- `status TEXT NOT NULL`: `PENDING`, `RESOLVED`, `REJECTED`.
- `created_at TEXT NOT NULL`: Timestamp.
- `operator_id TEXT`: Operator performing resolution.
- `verified_at TEXT`: Timestamp of resolution.

---

## 3. Database Maintenance & Backup Runbook
- Backups are performed via PowerShell script `deploy/scripts/backup.ps1`.
- Backups are compressed with gzip and verified with SHA-256 checksums in `deploy/backups/`.
- Restoration is verified via `deploy/scripts/restore.ps1`.
