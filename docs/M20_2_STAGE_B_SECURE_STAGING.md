# BICONNECT M20.2 — STAGE B: SECURE ENCRYPTED STAGING REPORT

**Document ID:** `DOC-M20-2-STAGE-B-STAGING-01`  
**Milestone:** M20.2 Stage B  
**Status:** `M20_2_STAGE_B_SINGLE_VOUCHER_CREATION_VERIFIED`  
**Date:** 2026-11-22  
**Staging Store:** `.private/staged_vouchers.json`  
**Staging Record ID:** `STG-95B24E6B0714`  

---

## 1. Cryptographic Architecture & Envelope Format

The newly generated voucher code was ingested directly into the air-gapped staging subsystem and encrypted using **AES-256-GCM** (NIST SP 800-38D) per the BiConnect cryptographic security specification.

### 1.1 Envelope Structure
```
enc:v2:v2_primary:<base64(12_byte_random_nonce + ciphertext + 16_byte_auth_tag)>
```
- **Primary Key ID:** `v2_primary` (32-byte authenticated AEAD key).
- **Nonce:** 96-bit cryptographically secure pseudorandom nonce generated via `os.urandom(12)`.
- **Integrity Tag:** 128-bit GCM authentication tag.

---

## 2. Staged Record Metadata

The complete record persisted in `.private/staged_vouchers.json`:

```json
{
  "staging_id": "STG-95B24E6B0714",
  "operation_id": "OP-M20-2-B01-20261122133033-9c71e5",
  "created_at": "2026-11-22T13:31:00.672584+00:00",
  "package_code": "BOT_1HARI_5GB",
  "user_group_id": 741675,
  "profile_id": "96141211864576049075804115818652",
  "provider_uuid": "ba2ae3bc6feb45f8b17d3d0317201f4a",
  "masked_code": "mn***df",
  "code_hash": "9acbc224d8af39b195b256e50ee435b252858867d87e36872f64b4618ca45ca6",
  "hmac_fingerprint": "41fa6571fa08da6da5e6566d5fe06d15a99ea4e84992383794b611e921d7b38c",
  "encrypted_code": "enc:v2:v2_primary:fRzQrR0jzjI6WJ...",
  "remark": "M20_2_STAGE_B_AUTHORIZED_PILOT_OP-M20-2-B01-20261122133033-9c71e5",
  "is_sellable": false,
  "is_production_ready": false,
  "customer_id": null,
  "audit_status": "M20_PILOT_STAGED_ISOLATED",
  "status": "STAGED_NOT_SELLABLE"
}
```

---

## 3. Air-Gap & Isolation Boundaries

1. **Zero Production Vault Mutation:**
   - Database: `/var/lib/biconnect/customer_vault.sqlite` on VPS `139.190.99.196` was **not** touched by this operation.
   - Record count in production SQLite remains exactly `40` (39 `AVAILABLE`, 1 `QUARANTINED`).
   - Querying for `code_hash = '9acbc224d8af39b195b256e50ee435b252858867d87e36872f64b4618ca45ca6'` in production SQLite returns `0 rows`.

2. **Zero Customer Linkage:**
   - `customer_id` is explicitly `null`.
   - `is_sellable` is explicitly `false`.
   - `status` is explicitly `STAGED_NOT_SELLABLE`.
   - No customer order or WhatsApp message was generated.

3. **Plaintext Protection:**
   - Raw voucher code is masked (`mn***df`) in all logs, audit trails, and documentation.
   - Decryption is restricted strictly to authorized runtime handlers with key `v2_primary`.
