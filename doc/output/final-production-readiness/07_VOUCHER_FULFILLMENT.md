# 07. Voucher Fulfillment Service (`VoucherFulfillmentService`)

## 1. Architectural Purpose
`VoucherFulfillmentService` (`backend/app/services/voucher_fulfillment.py`) is the single decoupled fulfillment engine in BiConnect. It isolates business logic from transport protocols (WhatsApp, Webhooks, REST API).

---

## 2. Fulfillment Modes
1. `SANDBOX_MOCK`:
   - Activated when `environment in ("development", "test", "sandbox")` or order prefix is `ORD-SBX-` / `ORD-SIM-`.
   - Generates simulated vouchers tagged with `VOUCHER MOCK (SANDBOX)`.
   - Never calls vendor network hardware.
2. `RUIJIE_READ_ONLY`:
   - Activated when `ruijie_mode == "mock"` or `ruijie_production_enabled == False`.
   - Verifies network telemetry using read-only API and allocates vouchers from pre-provisioned inventory.
3. `PRODUCTION_PENDING_APPROVAL`:
   - Activated in production when live vendor writes require operator approval.
4. `PRODUCTION_LIVE`:
   - Certified live provisioning with operator approval.

---

## 3. Cryptographically Secure Hotspot Passwords
Hotspot authentication passwords are generated via:
```python
def generate_secure_hotspot_password(length: int = 6) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))
```
- Exactly 6 characters.
- Lowercase `a-z` and digits `0-9`.
- Generated using OS entropy (`secrets` module), completely avoiding weak pseudo-random generators.

---

## 4. Real Ruijie Voucher Inventory Allocation
In production mode, read-only mode, or when inventory allocation is active:
1. `VoucherFulfillmentService` attempts atomic reservation via `store.reserve_inventory_voucher(package_code, order_id, phone)`.
2. **Atomic Concurrency Protection:** Employs an acquisition loop to guarantee that simultaneous buyers competing for limited inventory cannot be assigned the same voucher code.
3. **Assigned Lifecycle:** Once reserved, `store.assign_reserved_voucher(inventory_id, order_id, phone)` transitions the status from `RESERVED` to `ASSIGNED` and logs an immutable audit ledger entry.
4. **Out-of-Stock Safety Guard:**
   - If available stock is 0, the order transitions to `OrderStatus.PAID_AWAITING_STOCK` with payment state `PaymentStatus.PAID`.
   - **Zero Fake Vouchers:** Under no circumstances are mock vouchers fabricated in production.
   - Enqueues an alert notification to `notification_outbox` (`PAID_AWAITING_STOCK`) for both customer reassurance and operator restock alerting.
5. **Resolution Workflows:**
   - **Restock Resolution:** `fulfill_awaiting_stock_order(order_id)` fulfills the pending order once new inventory is imported.
   - **Refund Resolution:** `refund_awaiting_stock_order(order_id, operator_id, reason)` transitions the order to `REFUNDED` and releases any held reservation.
   - **Manual Resolution:** `manual_assign_voucher(order_id, voucher_code, operator_id)` allows direct administrative provisioning.

---

## 5. Package Renewal Queue Architecture
When a customer purchases a voucher while already possessing an active voucher with remaining quota:
1. `VoucherFulfillmentService` detects existing active vouchers via `store.get_active_vouchers_for_customer(phone)`.
2. Rather than overwriting or prematurely terminating the running voucher, the new voucher is stored and queued in `voucher_renewal_queue`.
3. The queue record maintains status `QUEUED`.
4. When the active voucher expires or is exhausted, the background scheduler or customer can activate the queued package seamlessly.

---

## 6. Notification Outbox Pattern
Every fulfillment action creates a durable outbox record in `notification_outbox`:
- `notification_type`: `"VOUCHER_ISSUED"` or `"PAID_AWAITING_STOCK"` or `"REFUND_PROCESSED"`.
- `payload`: Contains order ID, voucher code, quota, duration, expiration in WIB, and queued/inventory metadata.
- Resilient delivery: Even if WhatsApp API.CO.ID is temporarily unreachable, notifications persist in the database and are dispatched reliably.
