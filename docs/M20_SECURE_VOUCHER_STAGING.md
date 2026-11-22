# BICONNECT M20 — SECURE VOUCHER STAGING ARCHITECTURE & SPECIFICATION

**Document ID:** `DOC-M20-STAGING-01`  
**Milestone:** M20  
**Status:** IMPLEMENTED & TESTED  
**Security Standard:** AES-256-GCM Authenticated Encryption · HMAC-SHA256 Fingerprinting · Strict Production Isolation  

---

## 1. Architectural Overview

The **Secure Voucher Staging** subsystem (`SecureVoucherStaging` in `backend/app/services/ruijie_write_pilot.py`) guarantees that newly generated technical pilot vouchers never enter production sellable inventory by accident.

Even when Ruijie Cloud successfully mints a voucher during a write test, the returned plaintext code is strictly isolated in a staging vault with cryptographic protection and zero allocation eligibility.

```
+-----------------------------------------------------------------------------------+
|                           RUIJIE CLOUD OPEN API                                   |
|                POST /service/api/open/auth/voucher/create/8141116                 |
+-----------------------------------------------------------------------------------+
                                          |
                                    (Plain codeNo)
                                          v
+-----------------------------------------------------------------------------------+
|                        BICONNECT WRITE PILOT RUNNER                               |
|       1. Extract provider UUID & codeNo                                           |
|       2. Generate SHA-256 code hash & masked code (RJ-***-XXXX)                  |
|       3. AES-256-GCM Encrypt: enc:v2:v2_primary:<nonce+ciphertext+tag>           |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                     ISOLATED STAGING VAULT (.private/staged_vouchers.json)        |
|  - is_sellable: False                                                             |
|  - is_production_ready: False                                                     |
|  - customer_id: None                                                              |
|  - audit_status: "M20_PILOT_STAGED_ISOLATED"                                       |
+-----------------------------------------------------------------------------------+
                                          |
                               (AIR-GAPPED SEPARATION)
                                          |
                                          x  <--- CANNOT BE QUERIED OR ALLOCATED
                                          v
+-----------------------------------------------------------------------------------+
|                 PRODUCTION VAULT (/var/lib/biconnect/customer_vault.sqlite)      |
|                      real_voucher_inventory (Sellable)                            |
+-----------------------------------------------------------------------------------+
```

---

## 2. Staged Voucher Schema Specification

Each staged record written to `.private/staged_vouchers.json` conforms to the following schema:

```json
{
  "staging_id": "STG-E8F7A1B2C3D4",
  "operation_id": "OP-M20-WRITE-PILOT-20261122170000-A1B2C3",
  "created_at": "2026-11-22T10:00:00Z",
  "package_code": "BOT_1HARI_5GB",
  "user_group_id": 741675,
  "profile_id": "96141211864576049075804115818652",
  "provider_uuid": "f78a2e1d0c4b4a9e9e8d7c6b5a4f3e2d",
  "masked_code": "RJ-***-5678",
  "code_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "encrypted_code": "enc:v2:v2_primary:B+...===",
  "remark": "M20_PILOT_VERIFIED_OP-M20-WRITE-PILOT-20261122170000-A1B2C3",
  "is_sellable": false,
  "is_production_ready": false,
  "customer_id": null,
  "audit_status": "M20_PILOT_STAGED_ISOLATED"
}
```

---

## 3. Cryptographic Invariants

1. **Authenticated Encryption:**  
   The plaintext voucher code is encrypted using `AESGCM` with a 96-bit unique random nonce (`os.urandom(12)`) and 128-bit authentication tag via `backend/app/core/voucher_crypto.py`.
2. **Deterministic Lookup Hash:**  
   `code_hash = SHA256(plaintext_code)` enables zero-leakage duplicate detection without requiring decryption.
3. **No Plaintext Storage:**  
   Plaintext voucher codes exist in memory strictly during response parsing and are immediately zeroed/overwritten upon encryption. Neither log files nor staging storage contain unmasked codes.
4. **Fulfillment Allocator Isolation:**  
   The production voucher reservation query (`reserve_available_voucher` in `backend/app/domain/customer_store.py`) queries strictly `real_voucher_inventory WHERE status = 'AVAILABLE' AND is_sellable = 1` in `/var/lib/biconnect/customer_vault.sqlite`. It has zero access or knowledge of `.private/staged_vouchers.json`.
