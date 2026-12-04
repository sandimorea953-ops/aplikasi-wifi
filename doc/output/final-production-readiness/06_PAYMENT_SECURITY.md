# 06. Payment Security & Fraud Prevention Architecture

## 1. Zero Unpaid Fulfillment Invariant
Under no circumstances may an order transition to `PAID` or receive an active voucher without authoritative cryptographic proof:
1. Proof A: An authentic, HMAC-verified HTTP notification from DOKU containing `transaction.status == "SUCCESS"`.
2. Proof B: An authentic, HMAC-signed response from DOKU's official `GET /orders/v1/status/{invoice}` returning `transaction.status == "SUCCESS"`.

User button clicks (such as "Konfirmasi", "Bayar", or "Saya Sudah Bayar") NEVER modify payment status to `PAID`.

---

## 2. Server-Side IDR Nominal & Invoice Matching
When a payment notification or reconciliation response arrives:
- Expected amount: `order.price_idr` (retrieved from the immutable database snapshot).
- Received amount: `order_data.amount` from DOKU.
- If `received != expected`:
  1. The system logs a `CRITICAL SECURITY ALERT: Amount mismatch!`.
  2. Order status transitions to `FULFILLMENT_MISMATCH`.
  3. Payment status transitions to `FAILED`.
  4. Voucher fulfillment is completely blocked.
  5. An HTTP 409 Conflict is returned to the caller.

---

## 3. Idempotency & Concurrency Defenses
- Single Logical Voucher per Order:
  `store.get_voucher_by_order_id(order_id)` checks if a voucher was already issued. If present, it reuses the existing voucher.
- Database Constraint:
  `customer_vouchers.code` is a PRIMARY KEY, and `customer_orders.order_id` is unique.
- Concurrency Locks:
  `voucher_concurrency_locks` table prevents race conditions when concurrent callbacks arrive simultaneously.

---

## 4. Replay & Tampering Prevention
- Timestamp Validation: DOKU notifications older than 300 seconds are evaluated against freshness windows.
- Inception Isolation: Inception payment requests are sent strictly server-side using secure secrets that are never exposed to the client.
- Tenant & Phone Isolation: Only the order owner's E.164 phone number can query or receive vouchers for that order.
