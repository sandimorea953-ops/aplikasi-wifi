# BICONNECT M31.2 — RELEASE READINESS & VERIFICATION REPORT

**Document Identifier:** `BICONNECT_M31_2_RELEASE_READINESS.md`  
**Milestone:** `M31.2 — Safety Closure & Checkout Hardening`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Git HEAD Snapshot:** `b1091f150a261cfbb805df72d301af8a1c8fb343` (`workspace_dirty: true` — uncommitted M28–M31.2 source snapshot captured verbatim in `v0.31.2-rc1`)  
**Release Candidate:** `v0.31.2-rc1` (Preserving `v0.31.1-rc1` unchanged)  
**Production Deployment:** **NOT DEPLOYED** (Local verification & package build only)  
**Final Verdict:** **`M31_2_STAGING_CONDITIONAL`**

---

## 1. EXECUTIVE SUMMARY & VERDICT RATIONALE

All M31.2 critical security and safety findings from M31.1 have been forensically investigated, fixed, and verified with clean post-edit test runs:

1. **Second-Trial Forensics (`PRIORITY 0`):** `TRIAL-M30-4-002` (`3EB01916664B42E3AA36C8`) is transparently classified as **`SENT` (authorization-limit violation)** in [BICONNECT_M31_2_WHATSAPP_FORENSICS.md](file:///C:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M31_2_WHATSAPP_FORENSICS.md), with historical SQLite records preserved untouched.
2. **Trial Budget Repair (`PRIORITY 1`):** Single-send trial authorization in `whatsapp-direct-adapter` now keys strictly to `config.trialId` inside a `BEGIN IMMEDIATE` SQLite transaction with a cross-`trial_id` seal, duplicate/guard ordering, and bounded send timeout (`504 TRANSPORT_TIMEOUT` -> `UNKNOWN`). **`29/29`** MockTransport tests pass (`exit 0`).
3. **Checkout & Catalog Hardening (`PRIORITY 2`):** Client-submitted price/quota overrides rejected (`422`, `extra="forbid"`), `mock_only` packages blocked in production (`400`), `/simulate-payment` blocked in production (`403`), demo simulation controls removed from default production `public-web` builds, and client-side fake `ORD-SBX`/`VC-*` fallbacks deleted ([BICONNECT_M31_2_CHECKOUT_HARDENING.md](file:///C:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M31_2_CHECKOUT_HARDENING.md)).
4. **Secrets & Environment Hardening (`PRIORITY 3`):** Non-development environments fail closed on missing, short, or dev-default secrets across both Python backend and Node Direct Adapter ([BICONNECT_M31_2_SECURITY_VERIFICATION.md](file:///C:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M31_2_SECURITY_VERIFICATION.md)).
5. **Release Candidate `v0.31.2-rc1` (`PRIORITY 6`):** Built and independently verified (`217` files, SHA-256 `64b13e6f80ef82411bd878ad402e3e95264b8185458fe817ec16f621f7c0c885`, zero secret/session leakage), while keeping `v0.31.1-rc1` intact.

### Why `M31_2_STAGING_CONDITIONAL` (Rather Than Unconditional `M31_2_STAGING_READY`)

- **Condition A — PostgreSQL Parity `NOT_EXECUTED`:** SQLite WAL mode is fully verified (`1,374/1,374` executed tests), whereas `223` PostgreSQL companion tests were skipped because no local/Docker PostgreSQL service is installed (`Test-NetConnection 127.0.0.1:5432` failed). Staging is approved **only for SQLite WAL safe-staging mode** until PostgreSQL tests run against an isolated PostgreSQL instance.
- **Condition B — Uncommitted Working Tree:** `v0.31.2-rc1` packages the working tree atop `b1091f150a261cfbb805df72d301af8a1c8fb343` (`workspace_dirty: true`). Operator should commit and tag this verified snapshot in Git before promoting beyond safe staging.
- **Condition C — Safe-Mode Only (Commercial / Live Writes Blocked):** Maintain `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `DOKU=sandbox`, `RUIJIE=mock`, `BAILEYS=MOCK`. Commercial activation remains blocked until the catalog conflict (`PACKAGES` 8 vs `BOT_PACKAGES` 10 and shared `ug=430317`) and external provider approvals are resolved.

---

## 2. FINAL REGRESSION VERIFICATION MATRIX (PRIORITY 5)

All checks below ran cleanly **after** all M31.2 code and test edits (`2026-12-01` `+07:00`):

| Suite / Check | Exact Command | Start -> End (`+07:00`) | PASS | FAIL / ERR | SKIP | Exit Code |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **Backend Full Regression (123 modules)** | `"C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" backend/scripts/run_all_backend_tests.py` | `16:05:41` -> `16:12:30` | **1,374** | **0 / 0** | **223** *(PG)* | **`0`** |
| **M31.2 Checkout/Secrets + M15.1 Safety** | `pytest backend/tests/test_m15_1_deployment_safety.py backend/tests/test_m31_2_checkout_and_secrets_hardening.py -v` | *(post-edit run)* | **16** | **0 / 0** | **0** | **`0`** |
| **WhatsApp Direct Adapter (`MockTransport`)** | `npm --prefix whatsapp-direct-adapter test` | `16:02:53` -> `16:02:54` | **29** | **0 / 0** | **0** | **`0`** |
| **Public Web Unit + `tsc` + Catalog + Build** | `cd public-web; npx tsc --noEmit; node --test unit/*.test.ts; node scripts/check-catalog.mjs; npm run build` | `16:04:31` -> `16:04:44` | **4 unit, 8 catalog, 8 SSR pages** | **0** | **0** | **`0,0,0,0`** |
| **Public Web Playwright E2E** | `cd public-web; npx playwright test` | `16:05:56` -> `16:06:19` | **54** | **0** | **0** | **`0`** |
| **Admin Dashboard Unit + `tsc` + Build** | `cd admin-dashboard; npx tsc --noEmit; node --test unit/*.test.ts; npm run build` | `16:04:45` -> `16:04:57` | **38 unit, 1 bundle** | **0** | **0** | **`0,0,0`** |
| **Admin Dashboard Playwright E2E** | `cd admin-dashboard; npx playwright test tests/admin.spec.ts` | `15:59:14` -> `16:00:17` | **72** | **0** | **0** | **`0`** |
| **Runtime Dependency Lock** | `python deploy/scripts/verify_runtime_dependencies.py backend/requirements.txt` | `16:13:21` -> `16:13:24` | **9 dists** | **0** | **0** | **`0`** |
| **PostgreSQL Isolated Parity Suite** | `docker ps`, `psql --version`, port `5432` check | *(no local runtime)* | — | — | **223** | **`NOT_EXECUTED`** |

---

## 3. RELEASE ARTIFACT INTEGRITY & CHECKSUMS (PRIORITY 6)

### 3.1 Preserved Prior Release (`v0.31.1-rc1`)

- **Archive:** `backend/test-output/releases/v0.31.1-rc1/biconnect-v0.31.1-rc1.tar.gz`
- **Verified SHA-256 (unchanged):** `7c4de70707f11786b63363233623b84a196e28319854841bd16befe584b6d17e`

### 3.2 New Release Candidate (`v0.31.2-rc1`)

- **Build Script:** `deploy/scripts/build_m31_2_release.py`
- **Archive:** `backend/test-output/releases/v0.31.2-rc1/biconnect-v0.31.2-rc1.tar.gz` (`1,154,185` bytes)
- **Checksum File:** `backend/test-output/releases/v0.31.2-rc1/biconnect-v0.31.2-rc1.sha256`
- **SHA-256:** `64b13e6f80ef82411bd878ad402e3e95264b8185458fe817ec16f621f7c0c885`
- **Manifest:** `backend/test-output/releases/v0.31.2-rc1/MANIFEST.json` (`build_timestamp_utc: 20261201T091243Z`, `217` source files / `218` tarball members including `MANIFEST.json`)
- **Verification Output (`verify_m31_2_release.py`, Exit `0`):**
  - `v0.31.1-rc1 preserved unchanged` (`7c4de707...`)
  - `v0.31.2-rc1 SHA-256 verified` (`64b13e6f...`)
  - `Archive exclusion audit PASSED (218 tar members, 0 leaks)` — zero `.env*`, `.private/`, `*.sqlite*`, `auth_info*`, `creds.json`, `node_modules`, `__pycache__`, private keys, or JWTs.
  - `Required file presence audit PASSED (19 required paths present)` — includes backend runtime closures, Alembic migrations, `backend/requirements.txt`, `deploy/scripts/{deploy_release,rollback,healthcheck,verify_release_manifest,verify_runtime_dependencies}.py|.sh`, systemd units (`biconnect-backend.service`, `biconnect-worker.service`), nginx configs (`biconnect-api.conf`, `biconnect-admin.conf`), `deploy/vps.safe-staging.env.example`, `deploy/vps.env.example`, `whatsapp-direct-adapter/src/`, `public-web/dist/`, and `admin-dashboard/dist/`.
  - `verify_release_manifest.verify(Path(tmp), "v0.31.2-rc1") PASSED: 217 files verified` (isolated temp extraction).

---

## 4. STAGING DEPLOYMENT & ROLLBACK RUNBOOK (NO PRODUCTION CHANGES EXECUTED)

> [!IMPORTANT]
> Only deploy `v0.31.2-rc1` to an isolated **safe-staging** host with non-default staging secrets provisioned in `/etc/biconnect/biconnect.env` (`BICONNECT_ENVIRONMENT=staging`, `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `DOKU=sandbox`, `RUIJIE=mock`, `BAILEYS=MOCK`). Do **not** deploy to production VPS.

### Safe-Staging Deployment Steps

1. Verify archive checksum before extraction on the staging host:
   ```bash
   sha256sum -c biconnect-v0.31.2-rc1.sha256
   ```
2. Extract to a clean staging directory and verify the manifest:
   ```bash
   mkdir -p /tmp/biconnect-v0.31.2-rc1
   tar -xzf biconnect-v0.31.2-rc1.tar.gz -C /tmp/biconnect-v0.31.2-rc1
   /opt/biconnect/venv/bin/python /tmp/biconnect-v0.31.2-rc1/deploy/scripts/verify_release_manifest.py /tmp/biconnect-v0.31.2-rc1 v0.31.2-rc1
   ```
3. Ensure `/etc/biconnect/biconnect.env` has strong non-default `BICONNECT_VOUCHER_ENCRYPTION_KEY`, `BICONNECT_ADMIN_*`, and adapter credentials (or keep `BICONNECT_DIRECT_ADAPTER_ENABLED=false`) modeled on `deploy/vps.safe-staging.env.example`.
4. Deploy atomically using the release transaction script:
   ```bash
   bash /tmp/biconnect-v0.31.2-rc1/deploy/scripts/deploy_release.sh v0.31.2-rc1 /tmp/biconnect-v0.31.2-rc1
   ```
   `deploy_release.sh` automatically checks `requirements.txt` equality, runs `pip check` + `verify_runtime_dependencies.py`, snapshots `$BASE/current` to `$BASE/deployment-state/v0.31.2-rc1`, swaps symlinks atomically, and verifies `/health`.

### Atomic Rollback Steps

If staging smoke checks or healthchecks fail after deploying `v0.31.2-rc1`, roll back immediately without touching the persistent SQLite database:

```bash
bash /opt/biconnect/current/deploy/scripts/rollback.sh v0.31.2-rc1
```

`rollback.sh` restores the exact prior release symlink (`$STATE/old-target`) recorded in `/opt/biconnect/deployment-state/v0.31.2-rc1/` while keeping database state intact.
