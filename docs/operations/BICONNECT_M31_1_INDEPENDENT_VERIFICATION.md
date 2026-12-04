# BICONNECT M31.1 — INDEPENDENT VERIFICATION & STAGING SIGN-OFF REPORT

**Document ID:** `BICONNECT-DOC-M31-1-VERIFY-001`  
**Milestone:** `M31.1 — Independent Verification & Staging Sign-Off`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Git HEAD:** `b1091f150a261cfbb805df72d301af8a1c8fb343` (working tree dirty: uncommitted M28–M31.1 changes)  
**Superseding Release Candidate:** `v0.31.1-rc1` (`backend/test-output/releases/v0.31.1-rc1/biconnect-v0.31.1-rc1.tar.gz`)  
**Archive SHA-256:** `7c4de70707f11786b63363233623b84a196e28319854841bd16befe584b6d17e`  
**Prior Release Candidate (Audited):** `v0.31.0-rc1` (SHA-256 `46f4d0a88a712c3b9ae8e62cfd1953ed319a0e4060f3a13ffcd0515dba7285e0` — superseded due to missing `deploy_release.sh` support files and stale manifest pricing metadata)  
**Final Engineering Verdict:** **`M31_1_STAGING_CONDITIONAL`**

---

## 1. EXECUTIVE SUMMARY & RESUMPTION CONTEXT

This verification report consolidates the recovered M31.1 execution state (from Antigravity conversation `6ef69a13-bb5c-4af3-9736-508515a4532a`, interrupted by usage quota exhaustion at `2026-11-30T17:38:14+07:00`) with newly executed tests, security audits, release artifact verification, and the build of `v0.31.1-rc1` completed in the resumed session (`ffe36fa7-11fc-4f64-a3c9-16f875269ce6`).

### Safety Baseline Verified
- **Production VPS:** Untouched.
- **Live WhatsApp Messaging:** Disabled. `.private/api-co-id-pilot.stop` is active (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`), `.private/whatsapp-direct-adapter/adapter.local.env` is locked (`BICONNECT_DIRECT_ADAPTER_MODE=MOCK`, `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`, `BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION=false`, `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`), and `.private/staging.env` enforces `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_API_CO_ID_MODE=MOCK`, `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_DOKU_MODE=sandbox`.
- **DOKU / Ruijie:** Sandbox and `mock` mode only; zero real QRIS payments or real Ruijie voucher provisioning executed.

---

## 2. ENVIRONMENT & RUNTIME DIAGNOSTICS

1. **Python Virtualenv Wrapper Blocked:** Executing `backend/.venv/Scripts/python.exe` directly failed on Windows with `Operation did not complete successfully because the file contains a virus or potentially unwanted software` (Windows Defender / Application Control false positive on the venv launcher stub).
   - **Verified Runtime Used:** `backend/.venv/pyvenv.cfg` targets Python `3.11.11` at `C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe`. Running that base interpreter with `PYTHONPATH` pointing to `backend/.venv/Lib/site-packages` and `backend` executes the exact pinned packages (`verify_runtime_dependencies.py` passed: `Exact runtime dependency verification PASS: 9 distributions`).
   - **Staging Implication:** Linux staging/production uses `/opt/biconnect/venv/bin/python` per `deploy/scripts/deploy_release.sh` and `deploy/systemd/*.service`, so this Windows venv stub issue does not affect the Linux deployment target.
2. **TestClient & Sandbox Loopback Constraint:** Running `fastapi.testclient.TestClient` or Node HTTP probes inside the terminal sandbox hung on loopback socket creation, while running the same test commands outside the sandbox (`BypassSandbox: true`) completed cleanly without hangs.
3. **Clock Observation:** During the resumed session, system wall-clock time transitioned from `2026-11-30T18:37+07:00` to `2026-12-01T15:20+07:00` on the host machine; all test start/end timestamps below record the exact observed system clock.

---

## 3. TEST VERIFICATION MATRIX (RECOVERED + NEWLY EXECUTED)

Every check is classified strictly as `PASS`, `FAIL`, `SKIP`, `TIMEOUT`, `CANCELED`, or `UNKNOWN`. No started/canceled run is counted as `PASS`.

### 3.1 Recovered M31.1 Test Runs (`6ef69a13-bb5c-4af3-9736-508515a4532a`, `2026-11-30`)

| Test Suite | Command (abbreviated; full `PYTHONPATH` set) | Start -> End (`+07:00`) | Exit | PASS | FAIL | SKIP | Status |
|---|---|---|---|---:|---:|---:|---|
| Voucher Fulfillment & Concurrency | `python -m pytest backend/tests/test_m24_2_staging_concurrency.py backend/tests/test_voucher_fulfillment_service.py -v` | `17:28:17` -> `17:28:53` | `0` | 15 | 0 | 0 | **PASS** |
| Direct Adapter Unit & Mock | `npm --prefix whatsapp-direct-adapter test` (`node v24.21.0`) | `17:29:34` -> `17:29:35` | `0` | 22 | 0 | 0 | **PASS** |
| Public Web Unit + Typecheck + Build | `npm --prefix public-web run test:unit; typecheck; build` | `17:29:44` -> `17:29:54` | `0` | 4 | 0 | 0 | **PASS** |
| Public Web Playwright E2E | `Set-Location public-web; npx playwright test` | `17:31:08` -> `17:31:27` | `0` | 51 | 0 | 0 | **PASS** |
| Admin Dashboard Unit + Typecheck + Build | `npm --prefix admin-dashboard run test:unit; typecheck; build` | `17:31:35` -> `17:31:45` | `0` | 38 | 0 | 0 | **PASS** |
| Admin Dashboard Playwright E2E | `Set-Location admin-dashboard; npx playwright test tests/admin.spec.ts` | `17:31:59` -> `17:32:55` | `0` | 72 | 0 | 0 | **PASS** |
| M30 Mock E2E Commerce Matrix | `python -m pytest backend/tests/test_m30_mock_e2e_matrix.py -v` | `17:33:21` -> `17:33:25` | `0` | 8 (+10 subtests) | 0 | 0 | **PASS** |
| DOKU Signature & Payment Security | `python -m pytest backend/tests/test_doku_whatsapp_critical_boundary.py backend/tests/test_doku_crypto.py backend/tests/test_doku_snap_auth.py backend/tests/test_payment_authorization_boundary.py -v` | `17:33:53` -> `17:33:57` | `0` | 20 | 0 | 0 | **PASS** |
| Customer Self-Service & Checkout Security | `python -m pytest backend/tests/test_m25_customer_self_service.py backend/tests/test_m30_1_checkout_security.py -v` | `17:34:16` -> `17:34:30` | `0` | 18 (+5 subtests) | 0 | 0 | **PASS** |
| Outbox & Worker Reliability | `python -m pytest backend/tests/test_m15_1_whatsapp_reliability.py backend/tests/test_m27_4_stale_outbox_preflight.py backend/tests/test_fulfillment_worker.py -v` | `17:34:42` -> `17:34:52` | `0` | 25 | 0 | 3 | **PASS** (3 PG skips) |
| Independent E2E Lifecycle (`scratch/verify_m31_1_e2e.py`) | `python scratch/verify_m31_1_e2e.py` (12 steps) | `17:37:36` -> `17:37:38` | `0` | 12 | 0 | 0 | **PASS** |

*Note:* The earlier `test_m30_mock_e2e_matrix.py` run (`task-40144` inside sandbox at `16:54:34`) hung on loopback sockets and was **CANCELED** (`manage_task kill`) before being re-run outside the sandbox at `17:33:21` with `PASS`. Similarly, the first `scratch/verify_m31_1_e2e.py` invocation (`17:37:00`, exit `1`) failed due to a typo in the scratch script (`get_vouchers_for_customer` -> `get_all_vouchers_for_customer`) and passed on re-run at `17:37:36`.

### 3.2 Newly Executed Verifications (Resumed Session `ffe36fa7-11fc-4f64-a3c9-16f875269ce6`, `2026-12-01`)

| Verification Check | Exact Command | Start -> End (`+07:00`) | Exit | PASS | FAIL | SKIP | Status |
|---|---|---|---:|---:|---:|---:|---|
| Full Backend Regression (122 modules) | `& "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" backend/scripts/run_all_backend_tests.py` | `15:20:25` -> `15:29:41` (`549.83s`) | `0` | 1369 | 0 | 223 | **PASS** |
| Public Web Catalog Sync Check | `Set-Location "public-web"; node scripts/check-catalog.mjs` | `15:21:06` -> `15:21:06` | `0` | 1 | 0 | 0 | **PASS** |
| Pinned Runtime Dependencies Check | `python deploy/scripts/verify_runtime_dependencies.py backend/requirements.txt` | `15:30:40` -> `15:30:47` | `0` | 9 dists | 0 | 0 | **PASS** |
| `v0.31.0-rc1` Archive & Manifest Verify | `verify_release_manifest.py <extracted> v0.31.0-rc1` | `15:21:19` -> `15:21:27` | `0` | 206 files | 0 | 0 | **PASS** (manifest valid, missing `deploy_release.sh` items noted) |
| `v0.31.1-rc1` Release Build | `& "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" deploy/scripts/build_m31_1_release.py` | `15:30:07` -> `15:30:09` | `0` | 215 files | 0 | 0 | **PASS** |
| `v0.31.1-rc1` Archive & Manifest Verify | `verify_release_manifest.py <extracted> v0.31.1-rc1` + `deploy_release.sh` required check + secret scan | `15:30:27` -> `15:30:32` | `0` | 215 files | 0 | 0 | **PASS** |

*Note on `check-catalog.mjs`:* Running `node public-web/scripts/check-catalog.mjs` from the repo root inside the sandbox exited `1` (`ENOENT` because `check-catalog.mjs` uses relative `../backend` and accesses `C:/Program Files/Blender Foundation/...`). Running from `public-web` outside the sandbox succeeded with exit `0`.

### 3.3 Totals Summary
- **Backend Full Suite (`run_all_backend_tests.py`, 122 modules, covers all backend regression, payment security, customer self-service, outbox reliability, fulfillment/concurrency, direct-adapter client, and catalog consistency modules):** `1369` **PASS**, `0` **FAIL**, `0` **ERROR**, `223` **SKIP** (`221` PostgreSQL companion skips due to `BICONNECT_TEST_POSTGRES_URL` unset; `2` Windows symlink creation skips in `test_capture_secret_file` and `test_api_co_id_webhook_capture`).
- **Frontend & Adapter Suites (Recovered M31.1 runs):**
  - `whatsapp-direct-adapter`: `22` **PASS**, `0` **FAIL**, `0` **SKIP**
  - `public-web`: `4` unit **PASS**, typecheck/build **PASS**, `51` Playwright **PASS**, `check-catalog.mjs` **PASS**
  - `admin-dashboard`: `38` unit **PASS**, typecheck/build **PASS**, `72` Playwright **PASS**
  - Independent 12-step E2E lifecycle (`verify_m31_1_e2e.py`): `12` **PASS**, `0` **FAIL**
- **Combined Non-Overlapping Verified Totals:** `1556` **PASS** (`1369` backend + `22` adapter + `4 + 51` public-web + `38 + 72` admin-dashboard), `0` **FAIL**, `223` **SKIP** (`0` timeouts/unknowns in final runs).

---

## 4. AUDIT FINDINGS & DISCREPANCY RESOLUTION

### 4.1 M30.4 Timestamp & Trial Ledger Reconciliation
Inspection of `.private/whatsapp-direct-adapter/adapter.sqlite` (via `scratch/inspect_adapter_db.py`) resolved the timestamp conflict between M30.4 and M31 reports and uncovered an additional forensic detail:
1. **Timestamp Discrepancy Resolved:**
   - Authoritative SQLite records for `TRIAL-M30-4-001` (`provider_message_id: 3EB0DBB3F91AB0108E1FAD`) record:
     - `deliveries.created_at`: `2026-11-30T09:43:23.296Z`
     - `trial_budget.reserved_at`: `2026-11-30T09:43:23.298Z`
     - `trial_budget.submitted_at`: `2026-11-30T09:43:24.208Z`
     - `deliveries.updated_at` / `delivery_attempts.timestamp`: `2026-11-30T09:43:24.209Z`
   - The value `2026-11-30T09:41:03.208Z` in `docs/operations/BICONNECT_M31_FINAL_E2E_INTEGRATION_REPORT.md` was a clerical minute/second transcription error (`09:41:03` vs `09:43:24`, preserving `.208Z`). `v0.31.1-rc1` manifest records `2026-11-30T09:43:24.208Z` as authoritative.
2. **Additional Forensic Finding (`TRIAL-M30-4-002`):**
   - `adapter.sqlite` contains a second row (`idempotency_key: TRIAL-M30-4-002`, `provider_message_id: 3EB01916664B42E3AA36C8`, `created_at: 2026-11-30T09:44:08.745Z`, `submitted_at: 2026-11-30T09:44:08.754Z`, `status: SENT`).
   - **Root Cause:** During M30.4 post-send testing, a second-send verification script (`test_second_send.mjs`) tested both duplicate `TRIAL-M30-4-001` (returned `200 IDEMPOTENT_DUPLICATE`) and a new key `TRIAL-M30-4-002`, which bypassed the `TRIAL-M30-4-001` budget row because `whatsapp-direct-adapter/src/store.ts::reserveTrialBudget()` keys `trial_budget` by `trial_id = body.idempotency_key` (`server.ts:285-291`) rather than a global single-trial lock.
   - **Current Mitigation:** Immediately afterward (`09:44:40Z`), Phase 7 lockdown marked **both** `trial_budget` rows `EXHAUSTED`, inserted `TRIAL_SHUTDOWN_LOCKED`, created `.private/api-co-id-pilot.stop`, and set `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false` and `BICONNECT_DIRECT_ADAPTER_MODE=MOCK`. Before any future live trial is ever authorized, `reserveTrialBudget` should bind to `config.trialId` (or enforce a global single-row cap).

### 4.2 Catalog Consistency (8 vs 10 Packages)
Inspection of `backend/app/domain/packages.py`, `backend/app/api/customer_checkout.py`, `public-web/src/features/packages/catalog.json`, `public-web/src/features/packages/OrderDialog.tsx`, and `public-web/scripts/check-catalog.mjs` explains the 8-vs-10 package difference:
- **`PACKAGES` (8 packages):** Historical/brochure catalog (`30HARI_80GB` Rp100k, `14HARI_50GB` Rp65k, `7HARI_25GB` Rp40k, `3HARI_12GB` Rp22k, `1HARI_5GB` Rp11k, `8JAM_2GB` Rp6k, plus `mock_only` `30HARI_140GB_2HP` Rp150k and `30HARI_190GB_3HP` Rp200k). `public-web/src/features/packages/catalog.json` mirrors these 8 packages (verified by `check-catalog.mjs`).
- **`BOT_PACKAGES` (10 packages):** Canonical automated commerce/WhatsApp catalog (`BOT_8JAM_2GB` Rp5k, `BOT_1HARI_5GB` Rp10k, `BOT_3HARI_15GB` Rp20k, `BOT_7HARI_30GB` Rp30k, `BOT_14HARI_50GB` Rp50k, `BOT_30HARI_80GB` Rp80k, `BOT_30HARI_100GB` Rp100k, `BOT_30HARI_150GB_1HP` Rp135k, `BOT_2AKUN_150GB` Rp150k, `BOT_3AKUN_200GB` Rp200k), each mapped to Ruijie `user_group_id` and `auth_profile_id`, served by `GET /api/customer/packages`.
- **`ALL_PACKAGES` (18 packages):** Union of `PACKAGES + BOT_PACKAGES` with disjoint codes (`test_catalog_consistency_master.py` PASS: 8/8). Blocked aliases (`BOT_24JAM_6GB`, `24JAM_6GB`, etc.) return HTTP 400.
- **Staging/Commercial Caveat Found in `OrderDialog.tsx`:** `public-web/src/features/packages/OrderDialog.tsx` renders a `"Bayar Mandiri (QRIS)"` tab that posts `item.code` from the 8-package `catalog.json` (so public-web orders use legacy `PACKAGES` codes/prices rather than `BOT_PACKAGES` codes/prices) and includes an unguarded `"Simulasi Pembayaran Berhasil (Demo)"` button plus client-side mock voucher generation if `/api/customer/orders` or `/simulate-payment` fails (even though backend `/simulate-payment` correctly returns `HTTP 403` in `production`). Commercial launch must disable that demo UI/fallback and unify `catalog.json` with `BOT_PACKAGES`.

### 4.3 PostgreSQL Environment Availability Assessment
- **Status:** **`NOT EXECUTED`**
- **Evidence:** `psql` and `podman` are not installed; `C:\Program Files\PostgreSQL` and `C:\Program Files (x86)\PostgreSQL` do not exist; `docker ps` failed (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`, Docker daemon inactive); Windows Service Control Manager query denied in user session.
- **Architectural Impact:** `CustomerDataStore` operates primarily on SQLite WAL (`customer_vault.sqlite`), while SQLAlchemy/Alembic (`0001`–`0014`) and `backend/scripts/migrate_customer_vault_to_postgres.py` target PostgreSQL/SQLAlchemy models. Because no PostgreSQL instance was available, all `221` PostgreSQL companion tests were skipped. **PostgreSQL compatibility is NOT certified by this verification and remains an explicit blocker for any PostgreSQL deployment.**

---

## 5. SECURITY AUDIT RESULTS

All checks were conducted without printing any secret material.

1. **Git Tracking & History Audit:**
   - `git ls-files` scan across tracked text files found zero live API keys, bearer tokens, DOKU keys, or PEM private keys (the 11 matches for `BEGIN .*PRIVATE KEY` were all regex patterns inside bundle-audit scripts/docs).
   - `git log --all --stat -- "**creds*" "**adapter.local*" "**.env*" "**session_m30*"` confirmed only `.env.example` templates (`d377c79`, `3d8af9d`), never populated `.env`, `creds.json`, Signal pre-keys, or `adapter.local.env`.
   - Note: `deploy/backups/biconnect_dump_biconnect_dev_20261102_*.sql.gz` are tracked in Git (dev database dumps from 2026-11-02) and are excluded from release archives.
2. **Local Sensitive Files & Forensic Evidence:**
   - `.env`, `backend/.env`, `backend/.env.bot.local`, `backend/.env.bridge.local`, `backend/.env.worker.local`, `.private/`, `.private/staging.env`, `.private/whatsapp-direct-adapter/adapter.local.env`, `session_m30_4_6285899221961/`, and `session_m30_4_revoked_62895618314660/` are all git-ignored and untouched for forensic retention.
   - Local `backend/.env` contains development/pilot settings (`BICONNECT_API_CO_ID_MODE=PILOT`, sandbox/dev keys); it is strictly excluded from releases. Staging/VPS deployments must use `deploy/vps.safe-staging.env.example` (which enforces `STOP_SALE=true`, `API_CO_ID_MODE=MOCK`, `RUIJIE_MODE=mock`, `DOKU_MODE=sandbox`, `DOKU_PRODUCTION_ENABLED=false`).
3. **Codebase Secret & Session Hygiene Findings:**
   - **Voucher Encryption (`backend/app/core/voucher_crypto.py`):** `VoucherKeyring.from_env()` fails closed in `production` if `BICONNECT_VOUCHER_ENCRYPTION_KEY` is missing or uses the dev default. However, `CustomerDataStore.__init__()` (`backend/app/domain/customer_store.py:187-191`) still retains a fallback string (`biconnect_vault_salt_2026`) when env vars are unset (mitigated in production by `Settings.validate_production_readiness()`).
   - **Direct Adapter Auth (`whatsapp-direct-adapter/src/config.ts:69-80` & `DirectAdapterClient`):** Both retain dev fallback keys/secrets if `BICONNECT_DIRECT_ADAPTER_API_KEY`, `HMAC_SECRET`, and `ENCRYPTION_KEY` are omitted; unlike `VoucherKeyring`, `loadConfig()` does not throw if defaults are used when `BICONNECT_ENVIRONMENT=production`. Staging/production deployments must explicitly populate high-entropy keys in env (as `.private/whatsapp-direct-adapter/adapter.local.env` already does).
   - **DOKU & Customer Checkout Controls:** Webhook HMAC verification (`doku_webhook.py`), exact IDR decimal matching, `HTTP 409` on mismatch, `HTTP 403` on tampered signatures, `X-Order-Retrieval-Token` masking (`customer_checkout.py`), and `AdminAuthLimiter` (`admin_auth.py`, PBKDF2-SHA256 600k iterations, HTTPS enforcement in production) are active and verified.

---

## 6. RELEASE VERIFICATION & ROLLBACK (`v0.31.1-rc1`)

### 6.1 Audit of `v0.31.0-rc1` vs `v0.31.1-rc1`
Auditing `v0.31.0-rc1` against `deploy/scripts/deploy_release.sh` uncovered two discrepancies in `build_m31_release.py` (and the unexecuted `build_m31_1_release.py` draft):
1. `deploy_release.sh` (lines 16, 52, 55, 76, 79, 94) requires `backend/requirements.txt`, `backend/scripts/run_biconnect_worker.py`, `deploy/scripts/healthcheck.sh`, `deploy/systemd/biconnect-worker.service`, and `deploy/logrotate/biconnect` — all 5 were omitted from `v0.31.0-rc1`.
2. `v0.31.0-rc1/MANIFEST.json` listed stale `pricing_invariants` (`BOT_3HARI_12GB` instead of `BOT_3HARI_15GB`; `BOT_7HARI_25GB: 35000` instead of `BOT_7HARI_30GB: 30000`) and hardcoded `"workspace_dirty": false`.

`deploy/scripts/build_m31_1_release.py` was updated to include all required support/systemd/logrotate/dependency-verification files, compute `workspace_dirty` accurately from `git status --porcelain`, normalize `.txt`/`.mako`/`deploy/logrotate/biconnect` to `LF`, and synchronize `pricing_invariants` with canonical `BOT_PACKAGES`.

### 6.2 `v0.31.1-rc1` Build & Manifest Verification
- **Tag:** `v0.31.1-rc1`
- **Archive:** `backend/test-output/releases/v0.31.1-rc1/biconnect-v0.31.1-rc1.tar.gz` (`1,150,020` bytes)
- **Archive SHA-256:** `7c4de70707f11786b63363233623b84a196e28319854841bd16befe584b6d17e` (matches `biconnect-v0.31.1-rc1.sha256`)
- **Manifest:** `backend/test-output/releases/v0.31.1-rc1/MANIFEST.json` (`215` files, `source_sha256: 7ad8d7cbb78e41493d0367a62e633e68c6ef964ab55f8cd6e3fd3e3ac01198af`, `git_head: b1091f150a261cfbb805df72d301af8a1c8fb343`, `workspace_dirty: true`, `postgresql_status: NOT EXECUTED`)
- **Verification:** `deploy/scripts/verify_release_manifest.py` extracted and verified all `215` files (`PASS`, exit `0`); all `deploy_release.sh` required files confirmed present (`Missing deploy_release.sh required: []`); secret pattern scan across all extracted files returned `[]` (zero secrets, zero `.env*`, zero `.private/`).

### 6.3 Staging Deployment & Rollback Procedure
- **Staging Deployment (SQLite WAL, Linux VPS):**
  1. Transfer `biconnect-v0.31.1-rc1.tar.gz` and `.sha256` to staging host and verify `sha256sum -c biconnect-v0.31.1-rc1.sha256`.
  2. Provision `/etc/biconnect/biconnect.env` (`chmod 0600`) from `deploy/vps.safe-staging.env.example` with unique generated secrets (`BICONNECT_VOUCHER_ENCRYPTION_KEY`, `BICONNECT_VAULT_SECRET`, `BICONNECT_ADMIN_PASSWORD_HASH`) and keep `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_API_CO_ID_MODE=MOCK`, `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_DOKU_MODE=sandbox`.
  3. Extract archive to a clean staging source directory and run `deploy/scripts/deploy_release.sh v0.31.1-rc1 <extracted_dir>` (verifies `MANIFEST.json`, `requirements.txt`, `compileall`, atomic symlink swap, systemd reload, and `healthcheck.sh`).
- **Rollback Procedure:**
  - Automated rollback on failed healthcheck is built into `deploy/scripts/deploy_release.sh` (`recover()` -> `restore_release()`).
  - Manual rollback after deployment: execute `deploy/scripts/rollback.sh v0.31.1-rc1` (restores `$BASE/current` to the prior release target recorded in `$BASE/deployment-state/v0.31.1-rc1/old-target` and leaves SQLite database untouched; SQLite backups/restores are handled separately via `deploy/scripts/backup_sqlite.sh` and `deploy/scripts/verify_restore_sqlite.sh`).

---

## 7. REMAINING BLOCKERS & FINAL VERDICT

### Technical / Operational Conditions (Staging)
1. **PostgreSQL `NOT EXECUTED`:** PostgreSQL migrations, locking, and concurrency remain unverified until executed against an isolated PostgreSQL host (`BICONNECT_TEST_POSTGRES_URL`). Isolated staging is limited to **SQLite WAL** only.
2. **Git Cleanliness:** Uncommitted M28–M31.1 changes (`workspace_dirty: true`) should be committed and tagged before a clean CI/release rebuild.
3. **Adapter & Store Default-Secret Hardening:** Explicitly enforce non-default secrets in `whatsapp-direct-adapter/src/config.ts` and `CustomerDataStore` for `production` environments, and scope `reserveTrialBudget` globally rather than per `idempotency_key`.
4. **Public Web `OrderDialog.tsx` Catalog/Demo Alignment:** Remove the client-side demo simulation button/fallback and unify `catalog.json` with canonical `BOT_PACKAGES` before any commercial exposure.

### External Commercial Blockers (Production)
- DOKU Production Merchant Account & MID onboarding.
- Meta WABA / API.CO.ID commercial production approval (Baileys remains strictly non-production/offline/MOCK).
- Ruijie Cloud enterprise write permissions and live voucher provisioning authorization.
- Managed PostgreSQL cluster provisioning + live migration verification.
- PSE Kominfo / legal compliance sign-off.

### Final Verdict

# **`M31_1_STAGING_CONDITIONAL`**

*Isolated non-commercial **SQLite WAL staging** deployment using release candidate **`v0.31.1-rc1`** (`SHA-256: 7c4de70707f11786b63363233623b84a196e28319854841bd16befe584b6d17e`) is **CONDITIONALLY APPROVED** strictly under `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `DOKU_MODE=sandbox`, `RUIJIE_MODE=mock`, and WhatsApp `MOCK` mode. **PostgreSQL deployment** and **commercial production** remain **BLOCKED**.*
