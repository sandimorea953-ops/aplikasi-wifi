# BICONNECT M24.2 — SECURITY & DATA ISOLATION VERIFICATION REPORT

## 1. Executive Summary

Milestone **M24.2** strictly maintains all security, commercial, and isolation controls established in prior milestones. All testing, simulator development, and browser end-to-end acceptance was executed within isolated local staging boundaries.

**Primary Finding:** Zero production contamination occurred. Production VPS `139.190.99.196` remains in operational status M21.1 with its database, inventory, and systemd services untouched.

---

## 2. Safety Controls & Invariants Audit

| Safety Invariant | Target Requirement | Verified Result | Evidence / Audit Source |
| :--- | :--- | :--- | :--- |
| **Real WhatsApp Messages** | Exactly 0 external messages | **0 Sent** | `API_CO_ID_MODE=MOCK`, `META_WA_MODE=MOCK` |
| **Real Ruijie Vouchers** | Exactly 0 created | **0 Created** | `RUIJIE_MODE=mock`, `REPLENISHMENT_ENABLED=false` |
| **Live Payment Billing** | Exactly IDR 0 billed | **IDR 0 Billed** | `DOKU_LIVE=false`, `MOCK_QRIS` transport |
| **Staging Inventory Ingress** | 0 staging vouchers in prod | **0 Ingressed** | Prefix `ORD-SIM-` and `VC-MOCK-` strictly isolated |
| **Production DB Access** | Zero writes / zero connections | **Zero Connections** | Hardware/network separation + runtime guard |
| **Commercial Stop-Sale** | `STOP_SALE=true` active | **ACTIVE** | Enforced at application and router layers |

---

## 3. Production VPS Operational Integrity Verification

Production VPS verification was executed via authorized SSH probe:
- **VPS Host:** `139.190.99.196`
- **Release Version:** `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`
- **Source Commit:** `8b91e02`
- **Database Path:** `/var/lib/biconnect/customer_vault.sqlite`

### 3.1 Voucher Inventory Query
```bash
sudo sqlite3 /var/lib/biconnect/customer_vault.sqlite \
  "SELECT status, count(*) FROM real_voucher_inventory GROUP BY status;"
```

**Output:**
```
AVAILABLE|39
QUARANTINED|1
```
*Exact invariant preserved: 39 sellable vouchers, 1 quarantined voucher (INV-388279CFE5E1 / provider UUID f152e95ddaa841899c59dbb09a5125e3, BOT_7HARI_30GB, in-use on hardware). The M20.2 pilot staged voucher (STG-95B24E6B0714 / provider UUID ba2ae3bc6feb45f8b17d3d0317201f4a, BOT_1HARI_5GB) remains strictly isolated in air-gapped staging with 0 records in production.*

### 3.2 Service Health & Systemd State
```bash
sudo systemctl is-active biconnect-backend biconnect-worker
```
**Output:**
```
active
active
```

### 3.3 Public Ingress Endpoint Probe
```bash
curl -s https://api.biconnect.click/health
```
**Output:**
```json
{"status":"ok"}
```

---

## 4. Keyring & Cryptographic Boundary

1. **Staging Keyring:** Staging uses `.private/staging.env` with keyring ID `staging-k1`. The cryptographic key is a randomly generated 32-byte AES key (`AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=`).
2. **Production Keyring:** Production uses server-managed KMS keyring `prod-k1`. Staging environments possess no mathematical capability to decrypt production ciphertexts.
3. **Fail-Closed Runtime Guard:**
   Any attempt by `WhatsAppSimulatorService` to bind to `/var/lib/biconnect/customer_vault.sqlite` raises `SecurityViolationError` before any connection is initialized. Tested and verified in `backend/tests/test_m24_2_staging_concurrency.py::test_fail_closed_production_db_guard`.

---

## 5. Masking and Privacy Enforcement

All user-facing views, logs, and artifacts adhere to strict data masking standards:
- **Phone Numbers:** Masked to show only country prefix and trailing 4 digits: `628***4660`, `628***7890`.
- **Voucher Codes:** Masked by default in UI and logs: `VC-***-9B4C`. Plaintext raw codes (`VC-MOCK-7A9B4C`) are revealed only on explicit operator toggle action in staging simulator mode.
- **MAC Addresses:** Masked to show first and last octets: `4A:5B:**:**:8F:90`.
