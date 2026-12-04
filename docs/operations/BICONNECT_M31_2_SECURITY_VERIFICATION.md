# BICONNECT M31.2 — SECURITY, SECRETS & DATABASE VERIFICATION REPORT

**Document Identifier:** `BICONNECT_M31_2_SECURITY_VERIFICATION.md`  
**Milestone:** `M31.2 — Safety Closure & Checkout Hardening (Priority 3, Priority 4 & Priority 5)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Audit Date:** `2026-12-01` (`+07:00`)  

---

## 1. SECRETS & NON-DEVELOPMENT FAIL-CLOSED HARDENING (PRIORITY 3)

All secret-bearing components across the Python backend and Node.js WhatsApp Direct Adapter were audited without printing or exposing any runtime credentials from `.env`, `backend/.env`, `.private/`, or session stores.

| Component / File | Pre-M31.2 Risk | M31.2 Fail-Closed Enforcement | Verified Behavior |
| :--- | :--- | :--- | :--- |
| **`whatsapp-direct-adapter/src/config.ts`** | Non-dev (`staging`/`production`) could fall back to `DEFAULT_DEV_API_KEY`, `DEFAULT_DEV_HMAC_SECRET`, or `DEFAULT_DEV_ENCRYPTION_KEY`, or load `.private/whatsapp-direct-adapter/adapter.local.env`. | `adapter.local.env` loading strictly gated to `initialEnv === 'development'`. Any non-development env (`BICONNECT_ENV !== 'development'`) throws `CONFIG_ERROR` on missing, short (`<32`), non-64-hex, or default dev secrets. `EXPERIMENTAL_BAILEYS` throws `EXPERIMENTAL_BAILEYS_FORBIDDEN_IN_PRODUCTION` when `production`. | `M31.2 Config Hardening` test (`npm --prefix whatsapp-direct-adapter test`: **29/29 PASS**) |
| **`backend/app/domain/customer_store.py`** | `CustomerDataStore.__init__` allowed fallback to `"biconnect_vault_salt_2026"` outside `development`. | Rejects missing, `<16`-char, `"biconnect_vault_salt_2026"`, and `"biconnect-default-master-secret-2026"` in all non-development environments (`RuntimeError: SECURITY_ERROR`). | `test_03_customer_store_fails_closed_on_missing_or_default_secret_in_production` + `test_m15_1_deployment_safety` (updated mock fixture env) — **PASS** |
| **`backend/app/core/voucher_crypto.py`** | Voucher encryption key resolution could accept default dev master secret/salt outside development. | Active encryption rejects `"biconnect-default-master-secret-2026"` and `"biconnect_vault_salt_2026"` when non-development. *(Note: legacy compatibility helper at line 235 retains read-only env lookup for pre-migration ciphertext compatibility only.)* | `test_voucher_crypto.py` & `test_05_validate_production_readiness_*` — **PASS** |
| **`backend/app/integrations/whatsapp/direct_adapter_client.py`** | `DirectAdapterClient` silently used `DEFAULT_DEV_ADAPTER_API_KEY` / `DEFAULT_DEV_ADAPTER_HMAC_SECRET` in staging/production. | Raises `RuntimeError` in non-development environments when `api_key` (`<16` chars or default dev) or `hmac_secret` (`<32` chars or default dev) is weak/missing/default. | `test_04_direct_adapter_client_fails_closed_on_missing_or_default_credentials_in_production` — **PASS** |
| **`backend/app/core/config.py`** | `Settings.validate_production_readiness()` validated DOKU/admin/vault secrets but did not check Direct Adapter dev-default credentials when enabled. | Rejects default/missing Direct Adapter API key/HMAC secret and rejects `"biconnect-default-master-secret-2026"` / `"biconnect_vault_salt_2026"` in non-dev readiness checks, alongside existing checks (`dev-admin-change-in-production` / `change_me_admin` / weak admin credentials / `ALLOW_UNSAFE_DEV_SECRET_DEFAULTS=true` blocked in prod). | `test_05_validate_production_readiness_rejects_default_adapter_and_vault_secrets` — **PASS** |
| **`whatsapp-direct-adapter/src/server.ts`** | Forbidden sender/recipient checks were enforced mainly in transport setup or trial gating, not uniformly across outbound HTTP requests. | Invalid adapter auth fails closed (`401`/`403`); outbound handler rejects `BLOCKED_PRODUCTION_PHONE` (`6285121114667`), `REVOKED_TEST_SENDERS` (`62895618314660`), sender-recipient collision, and un-allowlisted trial recipients before budget mutation. Does not silently switch to live transports (`MOCK` remains default). | `M31.2 Guards` test (`whatsapp-direct-adapter`: **29/29 PASS**) |

### Test File Adjustment Found During Full Regression

During the initial post-hardening full 123-module backend regression run (`task-264`), `test_m15_1_deployment_safety.py::test_production_default_path_existing_vault_does_not_skip_migration` raised `RuntimeError: SECURITY_ERROR: Non-development environments require an explicit non-default BICONNECT_VOUCHER_ENCRYPTION_KEY or BICONNECT_VAULT_SECRET (>= 16 chars)` because its test fixture patched `BICONNECT_ENVIRONMENT='production'` without setting an encryption key in `os.environ`. Passing a synthetic test-only key (`test-only-production-vault-key-m15-1`) in that migration fixture resolved the error while keeping missing-key fail-closed behavior strictly enforced and tested in `test_m31_2_checkout_and_secrets_hardening.py`.

---

## 2. DATABASE READINESS & POSTGRESQL ASSESSMENT (PRIORITY 4)

| Target / Environment | Verification Status | Outcome / Details |
| :--- | :--- | :--- |
| **SQLite (WAL Mode)** | **EXECUTED & VERIFIED** | Primary test and staging runtime database across `backend` tests and `whatsapp-direct-adapter` (`BEGIN IMMEDIATE` locking + AES-256-GCM at-rest encryption). |
| **PostgreSQL (Isolated Disposable Instance)** | **`NOT_EXECUTED`** | Checked local workstation (`docker ps` -> Docker daemon not running; `psql --version` -> not installed; `Test-NetConnection 127.0.0.1 -Port 5432` -> `TcpTestSucceeded: False`, exit `0`). No production PostgreSQL database was accessed. SQLite tests are **not** treated as proof of PostgreSQL runtime compatibility; PostgreSQL companion suites remain reported as architectural skips. |

---

## 3. SAFETY INVARIANT VERIFICATION

Verified maintained throughout M31.2 execution:
- `BICONNECT_STOP_SALE_ENABLED`: `true` (`.private/api-co-id-pilot.stop` preserved active)
- `BICONNECT_LIVE_WRITES_DISABLED`: `true`
- `BICONNECT_DOKU_MODE`: `sandbox`
- `BICONNECT_RUIJIE_MODE`: `mock`
- `BICONNECT_DIRECT_ADAPTER_MODE`: `MOCK` (`BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`)
- Historical `.private/whatsapp-direct-adapter/adapter.sqlite` trial rows (`TRIAL-M30-4-001` and `TRIAL-M30-4-002`): **Unmodified**.
- Release candidate `v0.31.1-rc1` (`biconnect-v0.31.1-rc1.tar.gz`, SHA-256 `7c4de70707f11786b63363233623b84a196e28319854841bd16befe584b6d17e`): **Preserved unchanged**.
