# BICONNECT M31.3 — GIT PROVENANCE & RELEASE ARTIFACT VERIFICATION REPORT

**Document Identifier:** `BICONNECT_M31_3_RELEASE_PROVENANCE.md`  
**Milestone:** `M31.3 — Catalog Reconciliation, PostgreSQL Acceptance & Reproducible Staging Release (Phase 6)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Base Git HEAD:** `b1091f150a261cfbb805df72d301af8a1c8fb343` *(docs: finalize release candidate tag and sha256 in sign-off document)*  
**Git Commit Action Status:** **`PENDING_OPERATOR_COMMIT_APPROVAL`** *(no automatic commit or remote push executed)*  
**Release Build Status (`v0.31.3-rc1`):** **`CONDITIONALLY_VERIFIED`** *(archive & manifest verified; Git tree uncommitted)*

---

## 1. RELEASE CANDIDATE ARTIFACT CHAIN (ALL PRIOR RELEASES PRESERVED)

| Release Tag | Archive Path | Size (Bytes) | Verified SHA-256 | Integrity Status |
| :--- | :--- | :---: | :--- | :---: |
| `v0.31.0-rc1` | `backend/test-output/releases/v0.31.0-rc1/biconnect-v0.31.0-rc1.tar.gz` | — | `46f4d0a88a712c3b9ae8e62cfd1953ed319a0e4060f3a13ffcd0515dba7285e0` | **`VERIFIED`** *(preserved unchanged)* |
| `v0.31.1-rc1` | `backend/test-output/releases/v0.31.1-rc1/biconnect-v0.31.1-rc1.tar.gz` | `1,150,020` | `7c4de70707f11786b63363233623b84a196e28319854841bd16befe584b6d17e` | **`VERIFIED`** *(preserved unchanged)* |
| `v0.31.2-rc1` | `backend/test-output/releases/v0.31.2-rc1/biconnect-v0.31.2-rc1.tar.gz` | `1,154,185` | `64b13e6f80ef82411bd878ad402e3e95264b8185458fe817ec16f621f7c0c885` | **`VERIFIED`** *(preserved unchanged)* |
| **`v0.31.3-rc1`** | `backend/test-output/releases/v0.31.3-rc1/biconnect-v0.31.3-rc1.tar.gz` | **`1,155,558`** | **`baa975a0fe714306ea5b294e3fdbfc791fe27b98be000098ce84e189dcb2caf2`** | **`VERIFIED`** *(source `sha256`: `81855895b1518a9422c5c0bb957bc2fbd7e54ceb976ff82404067934ec187ba2`, built `20261201T094112Z`)* |

---

## 2. `v0.31.3-rc1` ARCHIVE COMPLETENESS & EXCLUSION VERIFICATION

Built via [build_m31_3_release.py](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/build_m31_3_release.py) and independently verified via `verify_m31_3_release.py` (isolated TempDir extraction, exit code `0`):

- **Source Provenance (`MANIFEST.json`):** `git_head: b1091f150a261cfbb805df72d301af8a1c8fb343`, `workspace_dirty: true`, `build_timestamp_utc: 20261201T094112Z`, `source_sha256: 81855895b1518a9422c5c0bb957bc2fbd7e54ceb976ff82404067934ec187ba2`.
- **Included Runtime Files (`217` verified files / `218` tarball members):**
  - Backend static import closure (`backend/app/main.py`, `api/{customer_checkout,orders,admin,doku_webhook,webhooks,bot,mayar_webhook}.py`, `domain/{packages,customer_store,order_snapshot,voucher_inventory,voucher_lifecycle,whatsapp_contract}.py`, `core/`, `services/`, `integrations/`).
  - Dependency manifest (`backend/requirements.txt` — **9/9 distributions** verified by `verify_runtime_dependencies.py`).
  - Database migrations (`backend/alembic.ini` + `0001_order_foundation.py` through `0014_m7_self_service.py`).
  - Deployment & rollback tooling (`deploy/scripts/{deploy_release,rollback,healthcheck,release_common,backup_sqlite,verify_restore_sqlite}.sh`, `{verify_release_manifest,verify_runtime_dependencies,build_*}.py`).
  - Systemd & Nginx configs (`deploy/systemd/biconnect-{backend,worker}.service`, `deploy/nginx/biconnect-{api,admin}.conf`, `deploy/logrotate/biconnect`, non-secret `deploy/vps.safe-staging.env.example` & `deploy/vps.env.example`).
  - Microservices & static frontends (`whatsapp-direct-adapter/src/` + configs, freshly built `public-web/dist/`, `admin-dashboard/dist/`).
- **Secret & Session Exclusion Audit:** **0 leaks** across 218 tarball members (`0` `.env*`, `.private/`, `*.sqlite*`, `auth_info*`, `creds.json`, `node_modules/`, `__pycache__/`, `*.pem`, `*.key`, or JWTs).
- **Rollback Compatibility:** Checked `deploy/scripts/rollback.sh` and `deploy_release.sh`: compatible with symlinked atomic swaps under `$BASE/releases/<tag>` and `$BASE/deployment-state/<tag>` without mutating SQLite databases.

---

## 3. WORKING TREE PROVENANCE & PROPOSED SCOPED COMMIT MANIFEST

Inspecting `git status --porcelain` reveals ~242 dirty paths spanning prior M11–M30 work alongside M31.1–M31.3 hardening. Per Phase 6 instructions (do not reset existing work, do not commit without operator authorization), existing work is preserved un-staged and classified below:

### Group A — Reviewed M31.1, M31.2 & M31.3 Release Changes (Proposed Scoped Commit)
- **Catalog, Checkout & Backend Security Hardening:**
  - `backend/app/domain/packages.py` (conflict detection `find_user_group_conflicts`, `validate_package_for_production_checkout`)
  - `backend/app/api/customer_checkout.py` (`ConfigDict(extra="forbid")`, production conflict/mock blocks, sandbox simulation gate)
  - `backend/app/api/orders.py` (`validate_package_for_production_checkout` in production while preserving 5-arg caller compatibility)
  - `backend/app/domain/customer_store.py`, `backend/app/core/config.py`, `backend/app/core/voucher_crypto.py`, `backend/app/integrations/whatsapp/direct_adapter_client.py` (fail-closed non-dev secrets)
  - `backend/tests/test_m15_1_deployment_safety.py`, `backend/tests/test_m31_2_checkout_and_secrets_hardening.py`, `backend/tests/test_m31_3_catalog_reconciliation.py`
- **WhatsApp Direct Adapter Trial Budget & Guards:**
  - `whatsapp-direct-adapter/src/{config,store,server}.ts`, `whatsapp-direct-adapter/tests/{m30_4_dry_run,trial_budget_security}.test.ts`
- **Frontend Checkout & Admin Alignment:**
  - `public-web/src/features/packages/OrderDialog.tsx`, `public-web/src/features/pages/CheckVoucherPage.tsx`, `public-web/tests/website.spec.ts`
  - `admin-dashboard/src/App.tsx`
- **Release Tooling & M31.1–M31.3 Operational Reports:**
  - `deploy/scripts/build_m31_{1,2,3}_release.py`
  - `docs/operations/BICONNECT_M31_1_INDEPENDENT_VERIFICATION.md`
  - `docs/operations/BICONNECT_M31_2_{WHATSAPP_FORENSICS,CHECKOUT_HARDENING,SECURITY_VERIFICATION,RELEASE_READINESS}.md`
  - `docs/operations/BICONNECT_M31_3_{CATALOG_RECONCILIATION,POSTGRESQL_ACCEPTANCE,SECURITY_REGRESSION,RELEASE_PROVENANCE,FINAL_STAGING_DECISION}.md`

### Group B — Pre-Existing M11–M30 Workspace Changes & Generated Artifacts (Separate Review Required)
- Earlier M11–M31 code/scripts/tests (`backend/app/services/network_controller/*`, `backend/scripts/*`, `deploy/cloudflared/`, `deploy/pm2/`, `local_agent/`, `tools/`, historical `docs/M11_*`–`docs/operations/BICONNECT_M31_*`) and binary/generated outputs (`docs/screenshots/*.png`, `docs/output/`, `test-results/`, `doc/`). Note `.env`, `.private/`, `backend/test-output/` remain excluded by `.gitignore`.

### Pending Approval Required
- **Operator Approval Needed:** Review Group A vs Group B paths, add `test-results/` / `docs/output/` to `.gitignore` if appropriate, and run a scoped `git add` + `git commit` prior to production tagging.
