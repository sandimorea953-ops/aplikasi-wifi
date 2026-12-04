# BICONNECT M17 — PRODUCTION VOUCHER INVENTORY VERIFICATION SPECIFICATION

- **Milestone:** M17 — Production Voucher Inventory Verification
- **Target Host:** Ubuntu 24.04 LTS VPS (`139.190.99.196`)
- **Target Database:** `/var/lib/biconnect/customer_vault.sqlite`
- **Batch Identifier:** `BATCH-CB98E9AE` (Source Tag: `PILOT-M16.7-20261120-B01`)
- **Verification Timestamp:** 2026-11-21 / 2026-11-22
- **Audit Verification Verdict:** `100% PASSED — M17_PRODUCTION_INVENTORY_IMPORTED_SAFE`

---

## 1. INVENTORY SCHEMA & TABLE INTEGRITY

Direct execution of `PRAGMA integrity_check` on `/var/lib/biconnect/customer_vault.sqlite` returned:
```
ok
```

The `real_voucher_inventory` table on the production database adheres to the hardened schema 0001:
- `inventory_id` (TEXT PRIMARY KEY)
- `package_code` (TEXT NOT NULL)
- `voucher_code` (TEXT NOT NULL) [Masked / Normalized Reference]
- `code_ciphertext` (TEXT NOT NULL) [AES-256-GCM NIST SP 800-38D envelope]
- `code_hash` (TEXT NOT NULL UNIQUE) [HMAC-SHA256 deterministic fingerprint]
- `status` (TEXT NOT NULL) [`AVAILABLE`, `RESERVED`, `ASSIGNED`]
- `source_batch_id` (TEXT NOT NULL)
- `created_at` (TEXT NOT NULL)
- `updated_at` (TEXT NOT NULL)

---

## 2. INVENTORY ALLOCATION BREAKDOWN BY PACKAGE

All 10 BOT packages have exactly 4 vouchers in status `AVAILABLE`. No package has any voucher in `RESERVED` or `ASSIGNED` state.

| Package Code | Group Name in Ruijie | Quota | Duration | Device Limit | Rate Limit | Unit Price | DB Count | Status |
|---|---|---|---|---|---|---|---|---|
| `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | 2 GB | 8 Hours | 1 Device | 5 Mbps / 5 Mbps | Rp5,000 | 4 | `AVAILABLE` |
| `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | 5 GB | 24 Hours | 1 Device | 5 Mbps / 5 Mbps | Rp10,000 | 4 | `AVAILABLE` |
| `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | 15 GB | 3 Days | 1 Device | 5 Mbps / 5 Mbps | Rp20,000 | 4 | `AVAILABLE` |
| `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | 30 GB | 7 Days | 1 Device | 5 Mbps / 5 Mbps | Rp30,000 | 4 | `AVAILABLE` |
| `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | 50 GB | 14 Days | 1 Device | 5 Mbps / 5 Mbps | Rp50,000 | 4 | `AVAILABLE` |
| `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | 80 GB | 30 Days | 1 Device | 5 Mbps / 5 Mbps | Rp80,000 | 4 | `AVAILABLE` |
| `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | 100 GB | 30 Days | 1 Device | 5 Mbps / 5 Mbps | Rp100,000 | 4 | `AVAILABLE` |
| `BOT_30HARI_150GB_1HP` | `BOT_30HARI_150GB_1HP` | 150 GB | 30 Days | 1 Device | 5 Mbps / 5 Mbps | Rp135,000 | 4 | `AVAILABLE` |
| `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | 150 GB | 30 Days | 2 Devices | 5 Mbps / 5 Mbps | Rp150,000 | 4 | `AVAILABLE` |
| `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | 200 GB | 30 Days | 3 Devices | 5 Mbps / 5 Mbps | Rp200,000 | 4 | `AVAILABLE` |
| **TOTAL** | — | — | — | — | — | — | **40** | **100% AVAILABLE** |

---

## 3. CRYPTOGRAPHIC ENCRYPTION AT REST & FINGERPRINTING

Verification checks executed against all 40 rows in `real_voucher_inventory`:

1. **Envelope Format:**
   - Prefix: `enc:v2:vault-primary-2026:`
   - Nonce length: 12 bytes (96 bits) CSPRNG
   - Auth Tag length: 16 bytes (128 bits) GCM
   - Verified that `code_ciphertext != voucher_code` across all 40 records.
   - Verification Result: **40 / 40 AES-256-GCM Encrypted (100%)**.

2. **Deterministic Search Hashes:**
   - Algorithm: HMAC-SHA256 with key identifier.
   - Distinct HMAC Hashes: **40** (0 duplicates / 0 collisions).
   - Distinct Normalized Codes: **40** (0 duplicates / 0 collisions).

3. **Plaintext Leakage Audit:**
   - Log files `/var/log/biconnect/`: **0** plaintext voucher credentials.
   - Console outputs & reports: **0** plaintext voucher credentials.
   - Database columns: **0** unencrypted credential storage.

---

## 4. INVENTORY AUDIT LEDGER PROVENANCE

The `inventory_audit_ledger` table serves as an append-only verifiable audit trail.
- Total Rows Generated: **40**
- Action: `IMPORT`
- Operator ID: `OP-ADMIN-M17-AUTHORIZED`
- Before Status: `NULL`
- After Status: `AVAILABLE`
- Timestamp Range: `2026-11-21T08:58:34Z`

---

## 5. HISTORICAL LEGACY SAFETY INVARIANTS

| Table | Expected Count | Actual Count | Mutation Status |
|---|---|---|---|
| `customer_orders` | 0 | 0 | **UNTOUCHED (0 changes)** |
| `customer_vouchers` | 0 | 0 | **UNTOUCHED (0 changes)** |
| `customer_devices` | 0 | 0 | **UNTOUCHED (0 changes)** |
| `customer_sessions` | 0 | 0 | **UNTOUCHED (0 changes)** |

Zero legacy records were overwritten, modified, or deleted during the import process.

---

## 6. BACKUP SNAPSHOT RECORD

Prior to the import execution, a full WAL-safe transactional backup was generated and verified:
- Backup Archive: `/var/backups/biconnect/customer_vault_20261121_085353.sqlite.gz`
- SHA-256 Checksum: `fb2a1d741721e5c315052c5e721caf25e26ef3ea494fceed073dfa3666d58dde`
- Isolated Restore Drill: `PASS` via `deploy/scripts/verify_restore_sqlite.sh`

---

## 7. SYSTEM HEALTH & RUNTIME PROBES

| Service / Endpoint | Port | Expected Status | Live Response | Verdict |
|---|---|---|---|---|
| `biconnect-backend` | 8792 | `active` | Active (Running) | **PASS** |
| `biconnect-worker` | — | `active` | Active (Running) | **PASS** |
| `nginx` | 8793, 8794 | `active` | Active (Running) | **PASS** |
| `cloudflared` | — | `active` | Active (Running) | **PASS** |
| `GET /health` | 8792 / 8794 | HTTP 200 `{"status":"ok"}` | `{"status":"ok"}` | **PASS** |
| `GET /ready` | 8792 / 8794 | HTTP 200 `{"status":"ready"}` | `{"status":"ready","checks":{"vault_sqlite":"ok",...}}` | **PASS** |
| Emergency Stop File | — | EXISTS | `/var/lib/biconnect/api-co-id-pilot.stop` EXISTS | **PASS** |
| STOP_SALE Flag | — | `true` | `BICONNECT_STOP_SALE_ENABLED=true` | **PASS** |
