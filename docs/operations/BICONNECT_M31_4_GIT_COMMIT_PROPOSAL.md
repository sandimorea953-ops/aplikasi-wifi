# BICONNECT M31.4 — SCOPED GIT COMMIT PROPOSAL & WORKING TREE HYGIENE PLAN

**Repository:** `C:\Users\CYBORG\BiConnect`  
**Base Commit (`HEAD`):** `b1091f150a261cfbb805df72d301af8a1c8fb343` (`docs: finalize release candidate tag and sha256 in sign-off document`)  
**Proposal Status:** **Pending operator business approval** *(No `git commit`, `git tag`, or `git push` was executed autonomously in M31.4.)*

---

## 1. Executive Summary

At `b1091f150a261cfbb805df72d301af8a1c8fb343`, `git status --porcelain` reports an accumulated dirty working tree spanning multiple milestones (**M11–M30 historical backlog**, **M31.1–M31.4 hardening/reconciliation**, **reference documentation dumps**, and **test/build outputs**), while `.gitignore` excludes local secrets, `.env` overrides, SQLite vaults, and `.private/`.

To produce a clean, auditable Git history without mixing unrelated changes, runtime artifacts, or sensitive files, this proposal separates every working-tree entry into scoped commit groups and explicit exclusion rules.

---

## 2. Classification Matrix & Scoped Commit Sequence

### Group A — Pre-M31.1 Backlog Stabilization (M11–M30 Application, Deployment & Test Foundation)
*Status: `Pending operator business approval`*

- **Backend application & scripts (pre-M31.1 core additions & modifications):**
  - `backend/app/main.py`, `backend/app/domain/order_snapshot.py`, `backend/app/services/customer_router.py`
  - `backend/app/api/network_controller.py`, `backend/app/services/admin_stock_command.py`, `backend/app/services/doku_reconciliation.py`, `backend/app/services/network_controller/*.py`, `backend/app/services/ruijie_stock_monitor.py`, `backend/app/services/ruijie_stock_service.py`, `backend/app/services/smart_fup.py`, `backend/app/services/whatsapp_health.py`
  - `backend/scripts/migrate_customer_vault_to_postgres.py`, `backend/scripts/run_all_backend_tests.py`, and pre-M31 operational scripts under `backend/scripts/` (`api_co_id_webhook_capture.py`, `audit_ruijie_live_stock.py`, `benchmark_workload.py`, `capture_secret_file.py`, `check_inventory_masked.ps1`, `disable_api_co_id_pilot.py`, `doku_sandbox_preflight.py`, `import_ruijie_vouchers.ps1`, `inventory_cli.py`, `pin_ruijie_tenant.py`, `run_biconnect_worker.py`, `run_doku_e2e_sandbox_acceptance.py`, `run_doku_uvicorn_isolated.py`, `run_doku_webhook_server.py`, `run_e2e_acceptance_scenarios.py`, `setup_ruijie_credentials.py`, `verify_sandbox_synthetic.ps1`)
  - Pre-M31 backend test suites under `backend/tests/` (`test_catalog_consistency_master.py`, `test_independent_price_integrity.py`, `test_m26_10_package_validation.py`, `test_native_information_pilot.py`, `test_ai_network_controller.py`, `test_api_capture_nginx_patch.py`, `test_api_co_id_durable_pilot.py`, `test_api_co_id_webhook_capture.py`, `test_api_co_id_webhook_secret_installer.py`, `test_api_hardening.py`, `test_capture_secret_file.py`, `test_doku_checkout_url_flow.py`, `test_doku_preflight.py`, `test_doku_reconciliation.py`, `test_doku_whatsapp_critical_boundary.py`, `test_m11_m14_workflow_hardening.py`, `test_m15_1_historical_read_compatibility.py`, `test_m15_1_whatsapp_reliability.py`, `test_m30_1_checkout_security.py`, `test_m30_2_trial_delivery_semantics.py`, `test_m30_3_trial_preparation.py`, `test_m30_mock_e2e_matrix.py`, `test_real_voucher_inventory.py`, `test_refund_semantics.py`, `test_ruijie_stock_integration.py`, `test_ruijie_tenant_discovery_and_auth.py`, `test_voucher_fulfillment_service.py`, `test_voucher_lifecycle_and_smart_fup.py`, `test_whatsapp_direct_adapter.py`, `backend/tests/fixtures/api_co_id_interactive_reply_shape.json`)
- **Frontend & WhatsApp adapter base (pre-M31.1):**
  - `public-web/package.json`, `public-web/playwright.config.ts`, `public-web/scripts/build.mjs`, `public-web/scripts/preview.mjs`, `public-web/src/App.tsx`, `public-web/src/components/Layout.tsx`, `public-web/src/content/pages.ts`, `public-web/src/features/packages/PackagesPage.tsx`
  - `admin-dashboard/scripts/build.mjs`, `admin-dashboard/unit/api.test.ts`
  - `whatsapp-direct-adapter/package.json`, `whatsapp-direct-adapter/src/index.ts`, `whatsapp-direct-adapter/src/security.ts`, `whatsapp-direct-adapter/src/types.ts`, `whatsapp-direct-adapter/src/transport/*`, `whatsapp-direct-adapter/tests/{baileys_guard.test.ts,mock_flow.test.ts,security.test.ts,store.test.ts}`
- **Deployment & sanitized config templates (pre-M31.1):**
  - `.env.example`, `deploy/vps.env.example`, `deploy/vps.safe-staging.env.example`, `deploy/cloudflared/config.yml.example`, `deploy/logrotate/biconnect`, `deploy/nginx/*`, `deploy/pm2/ecosystem.config.js`, `deploy/systemd/*`, pre-M31 scripts in `deploy/scripts/` (`bootstrap_*.sh`, `build_m16_9_release.py`, `build_m17_1_release.py`, `build_m30_*.py`, `build_m31_release.py`, `dry_run_ubuntu_vps.py`, `healthcheck.sh`, `install_*`, `private_tree_manifest.py`, `receive_*`, `recover_safe_r2_readonly.py`, `release_common.sh`, `rollback.sh`, `run_m15_local_tests.py`, `test_*`, `verify_*`), `tools/cloudflare-security/*.{py,json,ps1}`
- **Milestone documentation (M11–M31.0):**
  - `docs/BICONNECT_*.md`, `docs/M11_*.md`–`docs/M19_*.md`, `docs/RUIJIE_*.md`, `docs/operations/BICONNECT_M28_*.md`, `docs/operations/BICONNECT_M29_*.md`, `docs/operations/BICONNECT_M30_*.md`, `docs/operations/BICONNECT_M31_{EXTERNAL_BLOCKERS,FINAL_E2E_INTEGRATION_REPORT,RELEASE_READINESS,SECURITY_ACCEPTANCE}.md`, `docs/security/*`

```powershell
# Suggested Commit 1 (Milestone docs + deploy/env templates + pre-M31 baseline):
git add .env.example deploy/cloudflared deploy/logrotate deploy/nginx deploy/pm2 deploy/systemd deploy/vps.env.example deploy/vps.safe-staging.env.example
git add deploy/scripts/bootstrap_*.sh deploy/scripts/dry_run_ubuntu_vps.py deploy/scripts/healthcheck.sh deploy/scripts/install_* deploy/scripts/private_tree_manifest.py deploy/scripts/receive_* deploy/scripts/recover_safe_r2_readonly.py deploy/scripts/release_common.sh deploy/scripts/rollback.sh deploy/scripts/run_m15_local_tests.py deploy/scripts/test_* deploy/scripts/verify_*
git add deploy/scripts/build_m16_9_release.py deploy/scripts/build_m17_1_release.py deploy/scripts/build_m30_*.py deploy/scripts/build_m31_release.py
git commit -m "chore(deploy): track pre-M31 deployment scripts, systemd/nginx templates, and sanitized env examples"
```

---

### Group B — M31.1 Independent Verification & Provenance
*Status: `Pending operator business approval`*

- `deploy/scripts/build_m31_1_release.py` *(2026-12-01 15:24:56)*
- `docs/operations/BICONNECT_M31_1_INDEPENDENT_VERIFICATION.md` *(2026-12-01 15:31:51)*

```powershell
git add deploy/scripts/build_m31_1_release.py docs/operations/BICONNECT_M31_1_INDEPENDENT_VERIFICATION.md
git commit -m "docs(release): record M31.1 independent verification report and rc1 builder"
```

---

### Group C — M31.2 Safety Closure, WhatsApp Trial Budget Hardening & Checkout Security
*Status: `Pending operator business approval`*

- `whatsapp-direct-adapter/src/config.ts` *(15:37:40)*
- `whatsapp-direct-adapter/src/store.ts` *(15:37:42)*
- `whatsapp-direct-adapter/src/server.ts` *(15:37:48)*
- `whatsapp-direct-adapter/tests/m30_4_dry_run.test.ts` *(15:38:19)*
- `whatsapp-direct-adapter/tests/trial_budget_security.test.ts` *(15:38:20)*
- `public-web/src/features/pages/CheckVoucherPage.tsx` *(15:40:22)*
- `backend/app/domain/customer_store.py` *(15:41:10)*
- `backend/app/integrations/whatsapp/direct_adapter_client.py` *(15:41:12)*
- `backend/app/core/config.py` *(15:41:13)*
- `backend/tests/test_m31_2_checkout_and_secrets_hardening.py` *(15:41:29)*
- `backend/app/core/voucher_crypto.py` *(15:42:04)*
- `deploy/scripts/build_m31_2_release.py` *(16:00:47)*
- `backend/tests/test_m15_1_deployment_safety.py` *(16:05:17)*
- `docs/operations/BICONNECT_M31_2_WHATSAPP_FORENSICS.md` *(16:03:29)*
- `docs/operations/BICONNECT_M31_2_CHECKOUT_HARDENING.md` *(16:07:11)*
- `docs/operations/BICONNECT_M31_2_SECURITY_VERIFICATION.md` *(16:07:13)*
- `docs/operations/BICONNECT_M31_2_RELEASE_READINESS.md` *(16:13:49)*

```powershell
git add whatsapp-direct-adapter/src/ whatsapp-direct-adapter/tests/ whatsapp-direct-adapter/package.json
git add backend/app/core/config.py backend/app/core/voucher_crypto.py backend/app/domain/customer_store.py backend/app/integrations/whatsapp/direct_adapter_client.py
git add backend/tests/test_m31_2_checkout_and_secrets_hardening.py backend/tests/test_m15_1_deployment_safety.py
git add public-web/src/features/pages/CheckVoucherPage.tsx
git add deploy/scripts/build_m31_2_release.py docs/operations/BICONNECT_M31_2_*.md
git commit -m "fix(security): harden WhatsApp trial budget authorization, voucher token retrieval, and key separation (M31.2)"
```

---

### Group D — M31.3 Catalog Reconciliation & Order Quarantine Boundary
*Status: `Pending operator business approval`*

- `public-web/src/features/packages/OrderDialog.tsx` *(16:20:34)*
- `admin-dashboard/src/App.tsx` *(16:20:36)*
- `public-web/tests/website.spec.ts` *(16:21:07)*
- `backend/tests/test_m31_3_catalog_reconciliation.py` *(16:25:22)*
- `deploy/scripts/build_m31_3_release.py` *(16:30:45)*
- `backend/app/api/orders.py` *(16:33:05)*
- `docs/operations/BICONNECT_M31_3_CATALOG_RECONCILIATION.md` *(16:30:46)*
- `docs/operations/BICONNECT_M31_3_POSTGRESQL_ACCEPTANCE.md` *(16:30:47)*
- `docs/operations/BICONNECT_M31_3_SECURITY_REGRESSION.md` *(16:42:37)*
- `docs/operations/BICONNECT_M31_3_RELEASE_PROVENANCE.md` *(16:42:38)*
- `docs/operations/BICONNECT_M31_3_FINAL_STAGING_DECISION.md` *(16:42:39)*

```powershell
git add backend/app/api/orders.py backend/tests/test_m31_3_catalog_reconciliation.py
git add public-web/src/features/packages/OrderDialog.tsx public-web/tests/website.spec.ts admin-dashboard/src/App.tsx
git add deploy/scripts/build_m31_3_release.py docs/operations/BICONNECT_M31_3_*.md
git commit -m "feat(catalog): align checkout UI, strict payment quarantine, and M31.3 audit evidence"
```

---

### Group E — M31.4 Canonical Catalog Single Source of Truth, E2E Sandbox Acceptance & Release Provenance
*Status: `Pending operator business approval`*

- `backend/app/domain/packages.py` *(16:54:14)*
- `backend/app/api/customer_checkout.py` *(16:54:17)*
- `backend/app/services/ruijie_replenishment.py` *(16:54:19)*
- `public-web/scripts/check-catalog.mjs` *(16:54:20)*
- `backend/app/api/admin.py` *(16:54:57)*
- `backend/tests/test_m31_4_sandbox_e2e_acceptance.py` *(16:59:15)*
- `deploy/scripts/build_m31_4_release.py` *(17:02:53)*
- `docs/operations/BICONNECT_M31_4_CATALOG_DECISION_MATRIX.md`
- `docs/operations/BICONNECT_M31_4_CANONICAL_CATALOG_ARCHITECTURE.md`
- `docs/operations/BICONNECT_M31_4_POSTGRESQL_TEST_REPORT.md`
- `docs/operations/BICONNECT_M31_4_E2E_SECURITY_RESULTS.md`
- `docs/operations/BICONNECT_M31_4_GIT_COMMIT_PROPOSAL.md`
- `docs/operations/BICONNECT_M31_4_FINAL_READINESS.md`

```powershell
git add backend/app/domain/packages.py backend/app/api/customer_checkout.py backend/app/api/admin.py backend/app/services/ruijie_replenishment.py
git add public-web/scripts/check-catalog.mjs backend/tests/test_m31_4_sandbox_e2e_acceptance.py
git add deploy/scripts/build_m31_4_release.py docs/operations/BICONNECT_M31_4_*.md
git commit -m "feat(catalog): unify canonical catalog SSOT projections and M31.4 release verification"
```

---

## 3. Unrelated / Auxiliary / Reference Files (Do Not Mix Into Core Release Commits)

These entries appear in `git status --porcelain` and should be reviewed separately, archived externally, or gitignored rather than bundled into M31 release commits:

| Path | Category | Recommendation |
|---|---|---|
| `docs/doku-reference/` | Saved HTML/JS/CSS DOKU documentation mirror | Move out of repo or keep in dedicated `docs-archive` commit |
| `docs/output/` | Historical mirror/duplicate of top-level `docs/*.md` | Deduplicate before committing to avoid dual doc copies |
| `doc/` | Empty/legacy folder check (`output`) | Review and clean up if redundant with `docs/` |
| `local_agent/` | Standalone helper (`adapters.py`, `agent.py`, `queue_store.py`, `biconnect-local-agent.service`) | Stage in separate feature commit if actively maintained |
| `docs/screenshots/*.png` | Binary screenshot updates from earlier UI runs | Commit separately or regenerate only when UI changes require it |
| `test-results/` | Playwright trace/report artifacts | Add `test-results/` to `.gitignore`; delete local output before clean commit |
| `backend/tests/test_isolated_vault.sqlite` | Test-generated SQLite artifact (`*.sqlite` ignored by `.gitignore`) | Never track; ensure test teardowns clean temporary files |

---

## 4. Protected Runtime State & Secrets (NEVER COMMIT)

Verified excluded via `.gitignore` rules (`.env`, `.env.*`, `!.env.example`, `.venv/`, `node_modules/`, `*.log`, `.private/`, `*.sqlite`, `*.sqlite3`, `*.dump`, `*.backup`, `scratch/`):

- `.private/**`: Live/sandbox SQLite vaults (`customer_vault.sqlite`, `pilot_isolated_vault.sqlite`, `staging_vault.sqlite`, `sandbox_vault.sqlite`, `whatsapp-transports.sqlite`, `.private/whatsapp-direct-adapter/adapter.sqlite`), `.private/api-co-id-pilot.stop`, `.private/ruijie_api.env`, `.private/staging.env`, `.private/doku_snap_*.pem`, `.private/backups/`, `.private/*.jsonl`, `.private/*.log`, `cloudflared.exe`
- `.env` *(untracked local env)*
- `scratch/**`, `whatsapp-bot/*.log`, `whatsapp-bot/dist/`, `whatsapp-bot/node_modules/`, `tools/cloudflare-security/__pycache__/`

---

## 5. Pre-Commit Verification Gate

Before executing any approved commit above, run:

```powershell
git diff --cached --name-only | Select-String -Pattern "(\.private|^\.env$|\.sqlite|\.pem|\.log|scratch)"
```

Expected output: **empty** (0 matches).
