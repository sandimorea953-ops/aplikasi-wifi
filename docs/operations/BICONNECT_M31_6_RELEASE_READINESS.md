# BICONNECT M31.6 — RELEASE READINESS & DEPLOYMENT PACKAGE

**Document Identifier:** `BICONNECT_M31_6_RELEASE_READINESS.md`  
**Milestone:** `M31.6 — Approved Commercial Catalog Migration & End-to-End Validation`  
**Release Tag:** `v0.31.6-rc1`  
**Final Readiness Verdict:** **`M31_6_CATALOG_MIGRATION_CONDITIONAL`**  
**PostgreSQL Test Status:** **`POSTGRESQL_NOT_EXECUTED`** (`223` architectural companion tests skipped)  
**Production Deployment Posture:** **`PACKAGE_BUILT_DEPLOY_DEFERRED`** *(zero VPS changes executed)*

---

## 1. Authoritative 10-Package Commercial Catalog Summary (`v0.31.6-rc1`)

Approval version: `M31.6-OPERATIONAL-APPROVED-2026-12-02` (`CANONICAL_CATALOG_REGISTRY`, `BOT_PACKAGES`, `project_website_catalog()`).

| SKU | Quota | Validity | Devices | Approved Price | Ruijie Group | Verification Status | Website Visibility | Checkout Eligibility |
|---|---:|---|:-:|-:|:-:|:---|:---|:---|
| `BOT_8JAM_2GB` | `2 GB` | `8 jam` (`480m`) | `1` | `Rp5,000` | `741674` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_1HARI_5GB` | `5 GB` | `1 hari` (`1440m`) | `1` | `Rp10,000` | `741675` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_3HARI_15GB` | `15 GB` | `3 hari` (`4320m`) | `1` | `Rp20,000` | `741676` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_7HARI_30GB` | `30 GB` | `7 hari` (`10080m`) | `1` | `Rp30,000` | `741679` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_14HARI_50GB` | `50 GB` | `14 hari` (`20160m`) | `1` | `Rp50,000` | `430316` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_30HARI_80GB` | `80 GB` | `30 hari` (`43200m`) | `1` | `Rp80,000` | `430305` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_30HARI_100GB` | `100 GB` | `30 hari` (`43200m`) | `1` | `Rp100,000` | `430317` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_30HARI_150GB_1HP` | `150 GB` | `30 hari` (`43200m`) | `1` | `Rp135,000` | `613337` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_2AKUN_150GB` | `150 GB` | `30 hari` (`43200m`) | `2` | `Rp150,000` | `656991` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |
| `BOT_3AKUN_200GB` | `200 GB` | `30 hari` (`43200m`) | `3` | `Rp200,000` | `430320` | `VERIFIED` | Visible | **ACTIVE / ELIGIBLE** |

Legacy SKUs `30HARI_80GB`, `14HARI_50GB`, `7HARI_25GB`, `8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB` are marked `DEPRECATED` (new checkout blocked `400`, historical read/fulfillment preserved); `30HARI_140GB_2HP` and `30HARI_190GB_3HP` are `MOCK_ONLY`; `1HARI_2GB`, `BOT_24JAM_6GB`, and `24JAM_6GB` are `BLOCKED`.

---

## 2. Release Artifact, Provenance & Integrity Checks (`v0.31.6-rc1`)

| Verification Check | Observed Result |
|---|---|
| **Release Archive** | [`biconnect-v0.31.6-rc1.tar.gz`](file:///C:/Users/CYBORG/BiConnect/backend/test-output/releases/v0.31.6-rc1/biconnect-v0.31.6-rc1.tar.gz) (`1,159,077` bytes, `217` bundled files + `MANIFEST.json` = `218` tar entries) |
| **Archive SHA-256** | `4ab5f81b3e1ded72544ca58bfc31dba75bbf75e9b94fddb602d61469354667c5` |
| **Manifest Verification** | `deploy/scripts/verify_release_manifest.py` against extracted tarball: **`EXTRACTED_MANIFEST_PASS=217`** |
| **Secret & Cleanliness Scan** | Source scan (`451` files): **`MATCH_COUNT=0`**; Tarball byte scan (`218` entries): **`SECRET_HITS=[]`** (zero `.env` live secrets, zero `.sqlite`/`.db` files) |
| **Runtime Dependencies** | `deploy/scripts/verify_runtime_dependencies.py backend/requirements.txt`: **`Exact runtime dependency verification PASS: 9 distributions`** |
| **Prior Release Preservation** | `v0.31.0-rc1` (`46f4d0a8...`), `v0.31.1-rc1` (`7c4de707...`), `v0.31.2-rc1` (`64b13e6f...`), `v0.31.3-rc1` (`baa975a0...`), `v0.31.4-rc1` (`99a009c2...`) untouched |
| **Safety Controls Verified** | `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_CATALOG_MODE=BOT`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`, `BICONNECT_DIRECT_ADAPTER_MODE=MOCK`, `.private/api-co-id-pilot.stop` (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`) |

---

## 3. Gate Decision & Remaining Condition Before Production Rollout

- **Why `M31_6_CATALOG_MIGRATION_CONDITIONAL` (not unconditional go-live):**
  1. **Commercial catalog migration is COMPLETE & PASSING** across backend (`1,390/1,390` executed PASS, `0` fail, `0` errors), Public Web (`4/4` unit + `57/57` Playwright + `10/10` catalog parity + SSR build), Admin Dashboard (`38/38` unit + `90/90` Playwright + Vite build), and WhatsApp Direct Adapter (`29/29` unit).
  2. **PostgreSQL Companion Suite (`223` tests) is `POSTGRESQL_NOT_EXECUTED`** on this Windows workstation because Docker Engine (`//./pipe/docker_engine`) and port `5432` are stopped.
  3. **Production safety posture (`STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, DOKU sandbox, Ruijie mock, Baileys disabled/offline)** remains intentionally locked.

---

## 4. Rollback Plan & Clean Git Commit Proposal

### Rollback Plan
1. **Catalog/Config Immediate Rollback (if staging anomalies arise):** Switch `BICONNECT_CATALOG_MODE=LEGACY` in staging env only if legacy SKU diagnostics are needed temporarily (checkout remains protected by `STOP_SALE=true`), or redeploy `v0.31.4-rc1` (`99a009c25fbded1a59e7708e243854ea7d15e8e916a0c73111105917056fa2`).
2. **Code Rollback:** Revert Commit Groups `A–F` via `git revert` while retaining historical order/voucher rows untouched.

### Clean Git Commit Proposal *(Not Executed)*
- **Commit Group A — Canonical Catalog & Domain Migration:** `backend/app/domain/packages.py`, `backend/app/domain/conversation_intents.py`, `backend/app/core/config.py`, `backend/app/api/{customer_checkout.py,orders.py,admin.py}`, `backend/app/services/{customer_router.py,voucher_fulfillment.py}`, `backend/app/integrations/whatsapp/native_information.py`
- **Commit Group B — Public Web 10-Package Migration:** `public-web/src/features/packages/{catalog.json,PackageCard.tsx,PackagesPage.tsx,OrderDialog.tsx}`, `public-web/src/features/home/HomePage.tsx`, `public-web/src/features/pages/InfoPages.tsx`, `public-web/src/content/pages.ts`, `public-web/scripts/check-catalog.mjs`, `public-web/tests/website.spec.ts`
- **Commit Group C — Admin Dashboard Catalog Switcher:** `admin-dashboard/src/App.tsx`, `admin-dashboard/src/lib/contracts.ts`
- **Commit Group D — Safety Config & Release Tooling:** `deploy/vps.safe-staging.env.example`, `deploy/scripts/build_m31_6_release.py`
- **Commit Group E — M31.6 Acceptance & Regression Tests:** `backend/tests/{test_packages_contract.py,test_customer_purchase_legacy.py,test_m31_4_sandbox_e2e_acceptance.py,test_m31_5_catalog_acceptance.py,test_m31_6_approved_catalog_migration.py}`
- **Commit Group F — M31.6 Operations Documentation:** `docs/operations/BICONNECT_M31_6_*.md`
- **Excluded / Never Commit:** `docs/screenshots/*.png` *(Playwright screenshot side-effect)*, `.private/`, `backend/test-output/`, scratch files.
