# BICONNECT M16.7 — ISOLATED IMPORT ACCEPTANCE REPORT

**Target Platform:** BiConnect Vault Subsystem (`backend/app/domain/customer_store.py`)  
**Isolated Database:** `.private/pilot_isolated_vault.sqlite`  
**Production Database:** `.private/customer_vault.sqlite` (Protected, Unmutated)  
**Batch Tag:** `PILOT-M16.7-20261120-B01`  
**Execution Date:** 21 November 2026  
**Status:** `ALL_ISOLATED_TESTS_PASSED_100_PERCENT`  

---

## 1. EXECUTIVE SUMMARY

The 40 pilot vouchers generated in Ruijie Cloud were submitted to an isolated acceptance test suite to verify inventory ingestion, idempotency, duplicate rejection, encryption at rest, atomic stock reservation, and paid-order safety.

All 6 acceptance test suites completed with a **100% pass rate**. The primary production database (`.private/customer_vault.sqlite`) was verified to remain completely untouched, ensuring zero risk of unapproved production state mutation.

---

## 2. TEST EXECUTION MATRIX & DETAILED RESULTS

| Test Suite | Objective | Expected Outcome | Actual Result | Status |
|---|---|---|---|---|
| **Test 1: Initial Import** | Import 40 parsed vouchers into clean isolated database | 40 Imported, 0 Duplicates, 0 Invalid | **40 Imported, 0 Duplicates, 0 Invalid** | **PASSED** |
| **Test 2: Idempotent Re-Import** | Re-submit exact same 40 vouchers to test idempotency | 0 Imported, 40 Duplicates Rejected | **0 Imported, 40 Duplicates Rejected** | **PASSED** |
| **Test 3: Encryption & Hash Audit** | Verify AES-256-GCM cipher, HMAC-SHA256 hash, and decryption | 40/40 encrypted, 40/40 hashed, roundtrip match | **40/40 Valid Ciphertext, 64-char Hash, Decrypt OK** | **PASSED** |
| **Test 4: Atomic Stock Reservation** | CAS reserve 1 voucher across all 10 BOT packages | 10 reservations OK, stock decrements to 3 | **10/10 Reserved, Available Count = 3 for all 10** | **PASSED** |
| **Test 5: Paid Order Invariant** | Attempt release of inventory assigned to verified PAID order | Release blocked, invariant strictly preserved | **Refused release for ORD-PILOT-PAID-01** | **PASSED** |
| **Test 6: Production DB Integrity** | Audit `.private/customer_vault.sqlite` for pilot records | 0 pilot records in production DB | **0 pilot records found in production DB** | **PASSED** |

---

## 3. TECHNICAL VERIFICATION DETAILS

### 3.1 Idempotency & Duplicate Rejection
When `store.import_inventory_batch` was invoked a second time with the identical 40 vouchers:
- The database unique constraint on `code_hash` (and `voucher_code`) triggered.
- `duplicate_count` was incremented to exactly `40`.
- `imported_count` was `0`.
- The database row count remained exactly `40`.

### 3.2 Cryptographic Security at Rest
Inspection of the `real_voucher_inventory` table in the isolated vault verified:
- **`code_ciphertext`:** Every record contains an authenticated AES-256-GCM payload with initialization vector and authentication tag.
- **`code_hash`:** Every record contains a deterministic 64-character hex HMAC-SHA256 digest computed with server secret salt, preventing rainbow table attacks.
- **Roundtrip Decryption:** `decrypt_voucher_code(code_ciphertext)` was executed for all 40 rows; every decrypted result strictly matched the original voucher code.
- **Presentation Layer Masking:** Calling `mask_voucher_code()` consistently formats raw codes into safe audit representations (e.g., `RJ-***-3cpt`).

### 3.3 Atomic Compare-And-Swap (CAS) Reservation
Atomic reservation was tested across each of the 10 BOT user groups:
```python
order_id = f"ORD-PILOT-CAS-{grp}"
res_item = store.reserve_inventory_voucher(grp, order_id, "62895618314660")
assert res_item.status == InventoryStatus.RESERVED
assert store.get_available_inventory_count(grp) == 3
```
- Exactly 1 voucher per package was atomically transitioned from `AVAILABLE` $\rightarrow$ `RESERVED`.
- Audit ledger table `inventory_audit_ledger` recorded `RESERVE` actions with timestamp and order ID.
- Available stock counts for each of the 10 packages accurately decreased from 4 to 3.

### 3.4 Paid Order Protection Invariant
A verified paid order `ORD-PILOT-PAID-01` (`OrderStatus.FULFILLED`, `PaymentStatus.PAID`) was registered and bound to a voucher. An explicit call to `release_reservation_for_order` was executed:
- The store evaluated the order snapshot and detected verified terminal payment.
- The store logged: `Refusing to release reservation for order ORD-PILOT-PAID-01: order is verified PAID/FULFILLED`.
- Return value was `False`, and inventory status remained untouched.

---

## 4. PRODUCTION VAULT IMMUTABILITY CONFIRMATION

An explicit SQL query was executed against the primary production vault (`.private/customer_vault.sqlite`):
```sql
SELECT count(*) FROM real_voucher_inventory WHERE source_batch_id='PILOT-M16.7-20261120-B01';
```
Result: **`0`**.

Zero pilot records exist in the production environment. Production import remains staged and pending explicit operator approval.
