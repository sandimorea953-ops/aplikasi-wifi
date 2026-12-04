# BICONNECT M31.5 — GIT PROVENANCE, LOCKFILE AUDIT & RELEASE CORRESPONDENCE

**Document Identifier:** `BICONNECT_M31_5_GIT_RELEASE_PROPOSAL.md`  
**Milestone:** `M31.5 — Business Sign-Off Preparation, PostgreSQL Recovery & Release Provenance (Phase 4)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Git `HEAD`:** `b1091f150a261cfbb805df72d301af8a1c8fb343` (`docs: finalize release candidate tag and sha256 in sign-off document`)  
**Git Execution Policy:** **No `git add`, `git commit`, `git tag`, or `git push` performed autonomously** *(Pending operator approval)*.

---

## 1. Repository Diff & Working Tree Audit

- **`git diff --stat HEAD` (Tracked Modifications):** **`41 files changed, 1210 insertions(+), 165 deletions(-)`**
  - Includes `admin-dashboard/src/App.tsx` (`+2`), `backend/app/api/admin.py` (`+9/-...`), `backend/app/api/orders.py` (`+23/-...`), `backend/app/core/config.py` (`+44/-...`), `backend/app/domain/customer_store.py` (`+214/-...`), `backend/app/domain/packages.py` (`+217`), `backend/app/services/ruijie_replenishment.py` (`+129 refactored`), `public-web/package.json` (`+1/-1`), `public-web/scripts/check-catalog.mjs` (`+19`), `public-web/src/features/packages/{OrderDialog.tsx,PackagesPage.tsx}`, `public-web/tests/website.spec.ts`, and `docs/screenshots/*.png`.
- **Untracked Files:** M11–M31.5 application modules, test suites, deployment scripts, systemd/nginx configs, milestone docs, plus auxiliary folders (`docs/doku-reference/`, `docs/output/`, `doc/`, `local_agent/`, `test-results/`).
- **Protected `.gitignore` Paths (Untracked & Never Staged):** `.env`, `.env.*` (except `!.env.example`), `.private/**` (SQLite vaults, PEM keys, `staging.env`, `ruijie_api.env`, `api-co-id-pilot.stop`, WhatsApp direct adapter SQLite/local env, `backups/`), `node_modules/`, `.venv/`, `__pycache__/`, `*.sqlite*`, `*.log`, `scratch/`.

---

## 2. Dependency Lockfile Audit

| Manifest / Lockfile | Git Status | Last Modified | Finding |
|---|---|---|---|
| `backend/requirements.txt` (`179` B) & `backend/requirements-dev.txt` (`34` B) | Clean (`tracked`, unchanged) | `2026-10-25` | `verify_runtime_dependencies.py`: **`9/9` distributions PASS** |
| `admin-dashboard/package.json` & `admin-dashboard/package-lock.json` | Clean (`tracked`, unchanged) | `2026-11-22` | Production Vite build & 72 Playwright tests green |
| `public-web/package-lock.json` | Clean (`tracked`, unchanged) | `2026-10-25` | Lockfile unchanged |
| `public-web/package.json` | Modified (`+1/-1` line) | `2026-11-29` | Changed `"build"` script only to `"npm run typecheck && node scripts/build.mjs"`; zero dependency changes |
| `whatsapp-bot/package-lock.json` & `whatsapp-bot/bridge/package-lock.json` | Clean (`tracked`, unchanged) | `2026-10-26`/`28` | Legacy bridge lockfiles untouched |
| `whatsapp-direct-adapter/package.json` | Untracked (new service) | `2026-11-29` | Pins `"baileys": "7.0.0-rc14"`, `"pino": "9.14.0"`, `"qrcode": "1.5.4"`, `"engines": { "node": ">=22.12.0" }`; note no `package-lock.json` is stored inside `whatsapp-direct-adapter/` (recommend running `npm --prefix whatsapp-direct-adapter install --package-lock-only` upon commit approval). |

---

## 3. Release Archive Correspondence (`v0.31.4-rc1` vs. Working Tree)

Verified directly against [`MANIFEST.json`](file:///C:/Users/CYBORG/BiConnect/backend/test-output/releases/v0.31.4-rc1/MANIFEST.json) & [`biconnect-v0.31.4-rc1.tar.gz`](file:///C:/Users/CYBORG/BiConnect/backend/test-output/releases/v0.31.4-rc1/biconnect-v0.31.4-rc1.tar.gz):
- **Archive SHA-256:** `99A009C25FBDED1A59E7708E24363854EA7D15E8E916A0C73111105917056FA2` (`1,156,075` bytes)
- **Total Bundled Files:** **`217` files** (`0` missing, **`0` SHA-256 mismatches** under LF text normalization against current workspace files)
- **Tracked vs. Untracked Inside Release Bundle:** **`131` Git-tracked files** + **`86` untracked workspace/dist/adapter/deploy files** (`workspace_dirty: true`, built on `git_head=b1091f150a261cfbb805df72d301af8a1c8fb343`)
- **Security & Exclusions Scan:** **`1,224` source/deploy files scanned -> `0` matches**; **`217` tarball files scanned -> `0` matches**. Preserved archives `v0.31.0-rc1` through `v0.31.4-rc1` remain bit-identical.

---

## 4. Scoped Commit Proposal (Extending [BICONNECT_M31_4_GIT_COMMIT_PROPOSAL.md](file:///C:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M31_4_GIT_COMMIT_PROPOSAL.md))

Retains Groups **A–E** from M31.4 unchanged and appends **Group F (M31.5)**:

- **Groups A–E:** Pre-M31 stabilization (`A`), M31.1 verification (`B`), M31.2 trial-budget/security hardening (`C`), M31.3 catalog UI/quarantine (`D`), and M31.4 canonical catalog SSOT (`E`) — exact file paths listed in [BICONNECT_M31_4_GIT_COMMIT_PROPOSAL.md](file:///C:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M31_4_GIT_COMMIT_PROPOSAL.md).
- **Group F — M31.5 Business Sign-Off, PostgreSQL Recovery & Cross-Layer Catalog Acceptance:**
  - `backend/tests/test_m31_5_catalog_acceptance.py`
  - `docs/operations/BICONNECT_M31_5_BUSINESS_APPROVAL_PACKET.md`
  - `docs/operations/BICONNECT_M31_5_POSTGRESQL_RECOVERY.md`
  - `docs/operations/BICONNECT_M31_5_CATALOG_ACCEPTANCE.md`
  - `docs/operations/BICONNECT_M31_5_GIT_RELEASE_PROPOSAL.md`
  - `docs/operations/BICONNECT_M31_5_FINAL_STATUS.md`

```powershell
# Proposed Group F commit (only AFTER operator approves Groups A–E):
git add backend/tests/test_m31_5_catalog_acceptance.py docs/operations/BICONNECT_M31_5_*.md
git commit -m "test(catalog): add M31.5 cross-layer SSOT acceptance suite and business/PG readiness package"
```

### Explicit Exclusions (Unrelated / Generated / Sensitive — Never Mixed)
- **Unrelated / Reference / Auxiliary (review separately):** `docs/doku-reference/`, `docs/output/`, `doc/`, `local_agent/`, `docs/screenshots/*.png`, `test-results/`
- **Credentials & Runtime Data (NEVER COMMIT):** `.env`, `.private/**`, `backend/tests/test_isolated_vault.sqlite`, `*.sqlite*`, `*.pem`, `*.log`, `scratch/**`, `node_modules/`, `.venv/`, `__pycache__/`, `backend/test-output/`
