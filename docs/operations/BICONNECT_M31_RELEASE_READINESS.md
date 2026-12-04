# BICONNECT M31 — RELEASE READINESS & DEPLOYMENT RUNBOOK

**Document ID:** `BICONNECT-DOC-M31-REL-001`  
**Milestone:** `M31 — Final Commerce Integration, Reliability & Operational Readiness`  
**Target Release Candidate:** `v0.31.0-rc1`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Date:** `2026-11-30T17:15:00+07:00`  
**Role:** Technical Release Manager & DevOps / SRE Lead  
**Release Verdict:** `READY FOR STAGING DEPLOYMENT (PRODUCTION PROVISIONING BLOCKED)`

---

## 1. RELEASE CANDIDATE PROVENANCE & MANIFEST

| Release Parameter | Value |
|---|---|
| **Release Tag** | `v0.31.0-rc1` |
| **Archive File** | `biconnect-v0.31.0-rc1.tar.gz` |
| **Relative Path** | `backend/test-output/releases/v0.31.0-rc1/biconnect-v0.31.0-rc1.tar.gz` |
| **Archive Size** | `1,141,885 bytes` (1.09 MB) |
| **Archive SHA-256 Checksum** | `46f4d0a88a712c3b9ae8e62cfd1953ed319a0e4060f3a13ffcd0515dba7285e0` |
| **Manifest Path** | `backend/test-output/releases/v0.31.0-rc1/MANIFEST.json` |
| **Total Included Runtime Files** | `206` |
| **Text Normalization** | Strict `LF` (`\n`) line endings across all script, code, and config assets |
| **Redaction Audit** | `PASSED` (Zero private keys, zero raw credentials in package) |

---

## 2. COMPONENT DEPLOYMENT READINESS MATRIX

| Subsystem | Build Artifact | Automated Test Status | Staging Deployment Status |
|---|---|---|---|
| **Public Web** | `public-web/dist/` (Client + SSR Prerender) | 51/51 Playwright tests PASS, 4/4 Unit PASS | **READY** |
| **Admin Dashboard** | `admin-dashboard/dist/` | 72/72 Playwright tests PASS, 38/38 Unit PASS | **READY** |
| **Backend Core** | `backend/app/` + Alembic Migrations | `test_m30_mock_e2e_matrix` (8/8 PASS), Core suites PASS | **READY** |
| **WhatsApp Direct Adapter** | `whatsapp-direct-adapter/src/` | 22/22 Tests PASS (MOCK mode active) | **READY (MOCK)** |
| **Systemd Services** | `deploy/systemd/` unit files | Verified locally, safe restart policies | **READY** |
| **Nginx Reverse Proxy** | `deploy/nginx/` configs | Tested path zoning, header security | **READY** |

---

## 3. STAGING DEPLOYMENT RUNBOOK

### 3.1 Pre-Flight Deployment Gates
Before extracting the release package on the staging server:
1. Verify SHA-256 checksum:
   ```bash
   sha256sum -c biconnect-v0.31.0-rc1.sha256
   ```
2. Verify SQLite database backup:
   ```bash
   bash /opt/biconnect/deploy/scripts/backup_sqlite.sh
   ```
3. Confirm environment safety configuration:
   ```ini
   BICONNECT_ENVIRONMENT=staging
   BICONNECT_STOP_SALE_ENABLED=true
   BICONNECT_AUTO_REPLENISHMENT_ENABLED=false
   BICONNECT_LIVE_WRITES_DISABLED=true
   BICONNECT_API_CO_ID_MODE=MOCK
   BICONNECT_RUIJIE_MODE=mock
   BICONNECT_DOKU_MODE=sandbox
   BICONNECT_DIRECT_ADAPTER_ENABLED=false
   BICONNECT_TRIAL_BUDGET_EXHAUSTED=true
   ```

### 3.2 Atomic Directory Extraction & Symlink Cutover
```bash
RELEASE_TAG="v0.31.0-rc1"
TARGET_DIR="/opt/biconnect/releases/${RELEASE_TAG}"
mkdir -p "${TARGET_DIR}"
tar -xzf "biconnect-${RELEASE_TAG}.tar.gz" -C "${TARGET_DIR}"

# Run database migrations
cd "${TARGET_DIR}/backend"
alembic upgrade head

# Atomic symlink switch
ln -sfn "${TARGET_DIR}" /opt/biconnect/current

# Restart services
sudo systemctl restart biconnect-backend.service
sudo systemctl reload nginx
```

### 3.3 Post-Deployment Smoke Verification
```bash
# 1. Healthcheck probe
curl -fsS http://127.0.0.1:8000/health

# 2. Public web catalog check
curl -fsS http://127.0.0.1:8000/api/customer/packages | jq '. | length'

# 3. Direct adapter mock probe
curl -fsS http://127.0.0.1:8788/health
```

---

## 4. ROLLBACK RUNBOOK

In the event of an unexpected fault during staging verification:

### Step 1: Trigger Rollback Script
```bash
bash /opt/biconnect/deploy/scripts/rollback.sh
```
The script automatically:
1. Identifies the previous working release in `/opt/biconnect/releases/`.
2. Atomically switches the `/opt/biconnect/current` symlink.
3. Restores SQLite database from pre-deployment snapshot if schema migrations were applied.
4. Restarts `biconnect-backend.service` and reloads Nginx.

### Step 2: Verification of Rollback State
```bash
curl -fsS http://127.0.0.1:8000/health
systemctl status biconnect-backend.service
```

---

## 5. OPERATIONAL RELEASE GATES & SUMMARY

* **Internal E2E Commerce:** Complete, verified, and automated.
* **Pricing Invariants:** Authoritative across all models (`BOT_30HARI_150GB_1HP` = Rp135.000, `BOT_2AKUN_150GB` = Rp150.000).
* **Live Messaging:** Budget permanently exhausted. Zero live sends permitted.
* **Release Artifact:** Generated, checksummed (`46f4d0a8...`), and reproducible.
* **Recommendation:** Deploy `v0.31.0-rc1` to isolated staging environment. Do NOT deploy to production without resolving external commercial and regulatory blockers.
