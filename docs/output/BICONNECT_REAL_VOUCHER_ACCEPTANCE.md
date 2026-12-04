# BICONNECT — REAL VOUCHER INVENTORY & PATH A ACCEPTANCE REPORT

**Primary Fulfillment Strategy:** **Path A — Pre-Provisioned Encrypted Voucher Inventory** (`BICONNECT_USE_VOUCHER_INVENTORY=true`, `BICONNECT_RUIJIE_MODE=mock`)  
**Path B (Live Ruijie Cloud Open API):** Blocked externally by vendor code 5 (`VENDOR_CODE_5_CAUSE_UNVERIFIED`); no live voucher minting or router write operations are active.

---

## 1. Security & Integrity Hardening Completed

1. **Exact `"UNUSED"` Status Matching Fix (`voucher_inventory.py`):** Fixed substring bug where `"USED" in "UNUSED"` falsely matched unused vouchers; implemented token-regex status verification so genuine `UNUSED` rows import cleanly while `USED` / `EXPIRED` / `DISABLED` rows fail closed.
2. **Expiration, Package & Mock-Only Rejection:** Import validator enforces valid package code mapping, rejects expired `expires_at` timestamps, rejects multi-device mock-only packages (`30HARI_140GB_2HP`, `30HARI_190GB_3HP` -> `PROFILE_NOT_AVAILABLE`, `0` live sellable stock), validates quota/duration/devices bounds, and masks codes (`RJ-***-1234`) in error logs & admin tables.
3. **CSV / TSV / JSON Ruijie Export Support:** `backend/app/domain/voucher_inventory.py` and `backend/scripts/inventory_cli.py` support `.csv`, `.tsv`, and `.json` exports (`preflight`, `import`, `summary`, `list`) verified in `test_07_tsv_json_csv_preflight_validation`.
4. **AES-256-GCM Storage & Atomic Mutex Allocation:** Imported vouchers are stored encrypted at rest via `VoucherKeyring` (`AES-256-GCM` + `HMAC-SHA256` dedup fingerprint). Stock reservation uses transactional mutex locking (`Scenario D`, `test_real_voucher_inventory` 9/9 PASS).
5. **Audit Sale Readiness Semantics:** Empty or depleted live inventory keeps orders cleanly in `PAID_AWAITING_STOCK` (`Scenario B`) or displays `CATALOG_READY` (`0` sellable) instead of fabricating credentials.

---

## 2. Operator Import & Pre-Pilot Acceptance Procedure

Once operator exports live unused single-device vouchers from Ruijie Cloud Console for supported Path A packages (`8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB`, `7HARI_25GB`, `14HARI_50GB`, `30HARI_80GB`):

```bash
# Step 1: Non-destructive preflight validation on VPS
sudo -u biconnect BICONNECT_ENVIRONMENT=production \
  BICONNECT_VAULT_DB_PATH=/var/lib/biconnect/customer_vault.sqlite \
  /opt/biconnect/venv/bin/python /opt/biconnect/current/backend/scripts/inventory_cli.py \
  preflight --file /tmp/ruijie_vouchers_batch.csv

# Step 2: Encrypted transactional import (only after READY_FOR_IMPORT verdict)
sudo -u biconnect BICONNECT_ENVIRONMENT=production \
  BICONNECT_VAULT_DB_PATH=/var/lib/biconnect/customer_vault.sqlite \
  /opt/biconnect/venv/bin/python /opt/biconnect/current/backend/scripts/inventory_cli.py \
  import --file /tmp/ruijie_vouchers_batch.csv --operator-id OP-LEAD-01

# Step 3: Verify masked inventory counts
sudo -u biconnect BICONNECT_ENVIRONMENT=production \
  BICONNECT_VAULT_DB_PATH=/var/lib/biconnect/customer_vault.sqlite \
  /opt/biconnect/venv/bin/python /opt/biconnect/current/backend/scripts/inventory_cli.py summary
```

**Physical Captive Portal Verification Gate:** Live smartphone login test using 1 issued `1HARI_5GB` voucher against Ruijie Reyee `RG-EG310GH-P-E` captive portal remains `PENDING_OPERATOR_HARDWARE_TEST`.
