# BiConnect M21.1 — Authorized Production Deployment Report

## Executive Summary

| Attribute | Deployment Value |
| :--- | :--- |
| **Milestone** | **BICONNECT M21.1 — AUTHORIZED FINAL PRODUCTION DEPLOYMENT** |
| **Final Milestone Verdict** | **`M21_1_PRODUCTION_DEPLOYED_AND_VERIFIED — COMMERCIAL_SALES_DISABLED`** |
| **Execution Timestamps** | **UTC:** 2026-11-23T03:50:00Z to 2026-11-23T04:15:00Z<br>**WIB:** 2026-11-23 10:50:00 to 2026-11-23 11:15:00+07:00 |
| **Source Git Commit** | [`8b91e028b030fcadcb8640733d3170a440156d9a`](file:///c:/Users/CYBORG/BiConnect) (`8b91e02`) |
| **Target Release ID** | `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` |
| **Verified Archive** | `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f.tar.gz` |
| **Verified SHA-256** | `dafcb9c172725c15bfa6d470445df6f50c12ea8f2cf7cb9787571063434e4a6e` |
| **Production VPS** | `139.190.99.196` (Ubuntu 24.04 LTS, Hostname: `BiConnect`) |
| **SSH User** | `biconnectadmin` |
| **Database File** | `/var/lib/biconnect/customer_vault.sqlite` |
| **Pre-Cutover Active Release** | `v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` (M17.1) |
| **Post-Cutover Active Release** | `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` (M21.1) |
| **Preserved Rollback Target** | `/opt/biconnect/releases/v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` (`/opt/biconnect/previous`) |
| **Pre-Deploy WAL-Safe Backup** | `/opt/biconnect/backups/customer_vault_backup_m21_1_20261123T035918Z.sqlite`<br>SHA-256: `d0573d859481966a16b2afcb3778c0afe4ebb11a5b2ec0ee6528f998d0f64e1d` (233,472 bytes) |
| **Production Vault Invariant** | Exactly **40 vouchers** (39 `AVAILABLE`, 1 `QUARANTINED` `INV-388279CFE5E1`)<br>Customer Orders: **0**, Customer Vouchers: **0**<br>`PRAGMA integrity_check`: **`ok`** |
| **Pilot Staged Voucher** | `STG-95B24E6B0714` (`ba2ae3bc6feb45f8b17d3d0317201f4a`, `BOT_1HARI_5GB`) strictly isolated, **0** references in live production vault |
| **Commercial Safety Flags** | `STOP_SALE=true`, WhatsApp `MOCK`, Ruijie `MOCK`, `LIVE_WRITES_DISABLED=True`, DOKU LIVE `DISABLED` |
| **Public Services** | `https://api.biconnect.click/health` -> HTTP 200 `{"status":"ok"}`<br>`https://admin.biconnect.click` -> HTTP 200 (Cloudflare Access Protected) |

---

## 1. Operator Authorization & Scope

By explicit operator directive, the deployment of release `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` to production VPS `139.190.99.196` was authorized conditional upon:
1. 100% verification of artifact checksum (`dafcb9c1...`).
2. Preservation of the existing production SQLite database (`/var/lib/biconnect/customer_vault.sqlite`).
3. Verified pre-cutover SQLite online backup and isolated restore drill.
4. Strict enforcement of commercial safety invariants (`STOP_SALE=true`, `LIVE_WRITES_DISABLED=True`).
5. Zero unapproved real provider writes, zero live sales activation, and zero gateway client disconnections.

---

## 2. Phase-by-Phase Verification & Execution Record

### Phase A: Local Release Integrity
- **Source Git SHA:** Commit `8b91e028b030fcadcb8640733d3170a440156d9a` (`8b91e02`).
- **Archive File:** `backend/test-output/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f.tar.gz`.
- **SHA-256 Checksum Calculation:**
  $$\text{SHA-256} = \mathbf{dafcb9c172725c15bfa6d470445df6f50c12ea8f2cf7cb9787571063434e4a6e}$$
  *Exact match to authorized checksum.*
- **Archive Inspection:**
  - 170 archive entries (169 payload files + `MANIFEST.json`).
  - Contains complete backend static import closure (`app/main.py`, `app/services/ruijie_replenishment.py`, `app/services/voucher_staging.py`, etc.).
  - Contains production-built Vite Admin Dashboard SPA (`admin-dashboard/dist/`, 21 files including CSS/JS/fonts).
  - Contains all deployment and operational scripts (`deploy_release.sh`, `rollback.sh`, `healthcheck.sh`, systemd units, logrotate, and Nginx configurations).
  - Excludes all development artifacts, test caches, `.env` files, `.git`, `node_modules`, and `.private` keys.
- **Dependency Compatibility:**
  - `backend/requirements.txt` matches production environment requirements exactly (9 distributions, identical comparison).

### Phase B: Production Environment Verification
- **Target Host:** Ubuntu 24.04 LTS (Kernel: `6.8.0-111-generic #111-Ubuntu SMP`, Uptime: 12 days, Hostname: `BiConnect`).
- **Resources:**
  - Root Disk: `55 GB` free of `58 GB` (6% usage).
  - Memory: `3,253 MB` available of `3,915 MB`.
- **Pre-Cutover Active Symlinks:**
  - `/opt/biconnect/current` -> `/opt/biconnect/releases/v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` (M17.1)
  - `/opt/biconnect/previous` -> `/opt/biconnect/releases/v2026.11.21-m16.9-20261121T083859Z-99b86e0e48` (M16.9)
- **Pre-Cutover Services:**
  - `biconnect-backend.service`: Active (Uvicorn listening on `127.0.0.1:8792`).
  - `biconnect-worker.service`: Active.
  - `nginx.service`: Active (Listening on loopback origins `8793` for admin, `8794` for API).
  - `cloudflared.service`: Active (Tunneling `api.biconnect.click` and `admin.biconnect.click`).
  - Pre-cutover health check: `http://127.0.0.1:8792/health` returned HTTP 200 `{"status":"ok"}`.

### Phase C: Production Inventory Baseline
Read-only forensic inspection of `/var/lib/biconnect/customer_vault.sqlite`:
- `PRAGMA integrity_check`: `ok`.
- Inventory Counts by Status:
  - `AVAILABLE`: **39**
  - `QUARANTINED`: **1**
  - `RESERVED`: **0**
  - `ISSUED`: **0**
  - Total: **40**
- Quarantined Record:
  - `inventory_id`: `INV-388279CFE5E1`
  - `package_code`: `BOT_7HARI_30GB`
  - `code_hash`: `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`
  - `notes`: `M20.2 Stage A: Cloud voucher in-use on hardware`
- Audit Ledger:
  - `LED-Q-40D36C99352A` (Action: `QUARANTINE`, Before: `AVAILABLE`, After: `QUARANTINED`, Reason: `CLOUD_ALREADY_IN_USE`, Operator: `OP-ADMIN-M20.2-AUTHORIZED`).
  - Total ledger rows: 41.
- Pilot Staged Voucher (`ba2ae3bc6feb45f8b17d3d0317201f4a` / `STG-95B24E6B0714`): **0 records in production vault**.

### Phase D: Mandatory Commercial Safety Verification
Verified `/etc/biconnect/biconnect.env` on VPS:
- `BICONNECT_STOP_SALE_ENABLED = true`
- `BICONNECT_API_CO_ID_MODE = MOCK`
- `BICONNECT_API_CO_ID_NATIVE_ENABLED = false`
- `BICONNECT_DOKU_MODE = sandbox`
- `BICONNECT_DOKU_PRODUCTION_ENABLED = false`
- `BICONNECT_RUIJIE_MODE = mock`
- `BICONNECT_RUIJIE_PRODUCTION_ENABLED = false`
- `BICONNECT_RUIJIE_OPEN_API_TRANSPORT_MODE = MOCK`

### Phase E: Database Backup and Restore Drill
1. Created online consistent backup using SQLite Backup API:
   - Destination: `/opt/biconnect/backups/customer_vault_backup_m21_1_20261123T035918Z.sqlite`
   - File Size: `233,472 bytes`
   - Permissions: `0640` owned by `biconnect:biconnect`
   - SHA-256 Checksum: `d0573d859481966a16b2afcb3778c0afe4ebb11a5b2ec0ee6528f998d0f64e1d`
2. Executed isolated restore drill into `/tmp/restore_drill_20261123T035918Z.sqlite`:
   - Restored database `PRAGMA integrity_check`: `ok`
   - Restored inventory counts: 39 `AVAILABLE`, 1 `QUARANTINED` (40 total)
   - Restored quarantine record: `INV-388279CFE5E1` intact
   - Restored audit ledger rows: 41 intact
   - Cleaned up temporary drill file.

### Phase F: Rollback Readiness
- Confirmed previous release directory `/opt/biconnect/releases/v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` exists and is complete.
- Confirmed `deploy/scripts/rollback.sh` is present and functional.
- Zero non-backward-compatible schema migrations required (old release and new release both operate on identical SQLite tables).

### Phase G: Authorized Atomic Deployment Execution
1. Streamed release archive `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f.tar.gz` to `/tmp/` on VPS.
2. Verified remote checksum via `sha256sum`: `dafcb9c1...` matches expected SHA-256.
3. Extracted archive to `/tmp/source-v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`.
4. Verified manifest preflight via `/opt/biconnect/current/deploy/scripts/verify_release_manifest.py`:
   `Release manifest verification PASS: 169 files`.
5. Executed authorized deployment pipeline:
   `sudo /opt/biconnect/current/deploy/scripts/deploy_release.sh "v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f" "/tmp/source-v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f"`
6. Pipeline Output:
   - Runtime dependencies verified (9 distributions).
   - Manifest verified (169 files).
   - Compiled bytecode for backend app and worker.
   - Symlinked persistent `.private` vault to `/opt/biconnect/shared/.private`.
   - Moved staging directory to `/opt/biconnect/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`.
   - Stopped `biconnect-worker` and `biconnect-backend`.
   - Atomically switched symlink `/opt/biconnect/current` to new release.
   - Reloaded systemd daemons and restarted `biconnect-backend` then `biconnect-worker`.
   - Executed healthcheck (`deploy/scripts/healthcheck.sh`):
     - `biconnect-backend` & `biconnect-worker`: **ACTIVE**
     - `/health`: **HTTP 200 OK**
     - `/ready`: **HTTP 200 READY**
   - Atomically linked `/opt/biconnect/previous` to previous M17.1 release.
   - Recorded state `HEALTHY` in `/opt/biconnect/deployment-state/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f/status`.

---

## 3. Phase H: Post-Deployment Acceptance Verification

### A. Release Identity Verification
- Active symlink: `/opt/biconnect/current` -> `/opt/biconnect/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`
- Rollback symlink: `/opt/biconnect/previous` -> `/opt/biconnect/releases/v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec`
- Deployment status: `HEALTHY`
- Persistent `.private` symlink: Valid (`/opt/biconnect/current/.private` -> `/opt/biconnect/shared/.private`)

### B. Service Health & Readiness
- `biconnect-backend.service`: **ACTIVE**
- `biconnect-worker.service`: **ACTIVE** (Log: `BiConnect background worker initialized (env=production, wa_mode=MOCK)`)
- `nginx.service`: **ACTIVE**
- `http://127.0.0.1:8792/health`: HTTP 200 `{"status":"ok"}`
- `http://127.0.0.1:8792/ready`: HTTP 200 `{"status":"ready","checks":{"vault_sqlite":"ok","production_config":"ok","ai_controller_mode":"DRY_RUN"}}`
- Public `https://api.biconnect.click/health`: HTTP 200 `{"status":"ok"}`
- Public `https://admin.biconnect.click`: HTTP 200 (Protected by Cloudflare Access)

### C. Production Inventory & Audit Ledger Invariants
- `real_voucher_inventory` status counts:
  - `AVAILABLE`: **39**
  - `QUARANTINED`: **1**
  - `RESERVED`: **0**
  - `ISSUED`: **0**
  - Total: **40**
- Quarantined voucher `INV-388279CFE5E1`: Hash `3c1e8e49c587...`, notes `M20.2 Stage A: Cloud voucher in-use on hardware`.
- Audit ledger entry: `LED-Q-40D36C99352A` (`OP-ADMIN-M20.2-AUTHORIZED`).
- Customer orders: **0**. Customer vouchers: **0**.
- Pilot staged voucher in prod DB: **0**.
- SQLite `PRAGMA integrity_check`: **`ok`**.

### D. Replenishment Engine & Pricing Invariants
- `LIVE_WRITES_DISABLED = True` (hard-coded safety invariant verified).
- Official 10 BOT package prices verified on production runtime:
  - `BOT_30HARI_150GB_1HP`: **IDR 35,000**
  - `BOT_2AKUN_150GB`: **IDR 150,000**
  - `BOT_8JAM_2GB`: **IDR 5,000**
  - `BOT_1HARI_5GB`: **IDR 10,000**
  - `BOT_3HARI_15GB`: **IDR 20,000**
  - `BOT_7HARI_30GB`: **IDR 30,000**
  - `BOT_14HARI_50GB`: **IDR 50,000**
  - `BOT_30HARI_80GB`: **IDR 80,000**
  - `BOT_30HARI_100GB`: **IDR 100,000**
  - `BOT_3AKUN_200GB`: **IDR 200,000**
- Replenishment proposals generated by `RuijieReplenishmentEngine` on production inventory:
  - 9 packages with 4 available stock evaluated as `HEALTHY` (proposed qty: 0).
  - `BOT_7HARI_30GB` with 3 available stock evaluated as `WARNING` (proposed qty: 5).
  - Proposals accurately reflect the single quarantined voucher.
  - Zero write dispatches triggered.

### E. Commercial Safety & Security Smoke
- `POST /orders` returns:
  `HTTP/1.1 503 Service Unavailable`
  `{"detail":"Voucher sales temporarily paused by operator stop-sale switch"}`
- Admin endpoints (`/api/admin/*`) reject unauthenticated requests with `HTTP 401 Unauthorized`.
- Journald backend and worker logs: Zero plaintext credentials or voucher codes leaked.
- Cleaned up temporary staging files on VPS.

---

## 4. Final Milestone Verdict

$$\mathbf{M21\_1\_PRODUCTION\_DEPLOYED\_AND\_VERIFIED \ — \ COMMERCIAL\_SALES\_DISABLED}$$

The deployment of BiConnect release `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` to production VPS `139.190.99.196` is complete, healthy, and verified across all production invariants. All commercial safety gates remain strictly enforced.
