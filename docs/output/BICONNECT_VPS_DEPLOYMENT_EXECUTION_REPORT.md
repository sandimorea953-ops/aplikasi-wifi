# BICONNECT — VPS DEPLOYMENT & SAFE-STAGING VERIFICATION REPORT

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Target VPS:** Biznet Gio NEO Lite (`139.190.99.196`, Ubuntu 24.04 LTS, West Java, user `biconnectadmin`, port `22`)  
**Active Release:** `/opt/biconnect/releases/v2026.11.10-safe-staging` (previous rollback target: `/opt/biconnect/releases/v2026.11.10-safe-staging-r2`)  
**Overall Deployment Verdict:** **`SAFE_STAGING_DEPLOYED_AND_VERIFIED`** *(All local VPS services, Nginx admin SPA `127.0.0.1:8793`, FastAPI backend `127.0.0.1:8792`, systemd units, WAL SQLite DBs, encrypted backup/restore, atomic rollback, UFW/Fail2ban security gates, and `STOP_SALE=true` safe-staging protections are live and verified; external Cloudflare Tunnel login/DNS routing and commercial Go-Live switches remain intentionally gated.)*

---

## 1. Local Pre-Flight & Dry-Run Verification Summary

- **Dry-Run Task Handling (`task-16912`):** `task-16912` (`backend\.venv\Scripts\python.exe deploy/scripts/dry_run_ubuntu_vps.py` launched inside the standard Windows sandbox) stalled after `TestClient` startup (`Last progress: 5m8s ago`) because `shutil.which("bash")` resolved to `C:\Windows\System32\bash.exe` (WSL shim) without a timeout in the Windows AppContainer sandbox (`Git Bash` also fails in the sandbox with `NtCreateDirectoryObject ... 0xC0000022`). `task-16912` was cancelled via `manage_task` and re-executed once with elevated host execution.
- **Final Dry-Run Execution (`deploy/scripts/dry_run_ubuntu_vps.py`):** **`14/14 CHECKS PASSED`** (exit code `0`), confirming pure LF endings and valid `bash -n` syntax on all `8` `.sh` scripts, hardened systemd unit templates, `Settings.validate_production_readiness() == []`, pinned `backend/requirements.txt` (`9` packages), WAL SQLite initialization (`tables=14`), `/health` and `/ready` probes, gzip/SHA-256 backup + isolated restore (`integrity=ok`), outbox/reminder worker startup tick, Cloudflare/Nginx config alignment, frontend `dist/index.html` artifacts (`admin-dashboard` & `public-web`), and rollback script integrity.
- **Local Workstation Vault Protection (`.private/customer_vault.sqlite`):** Verified untouched and read-only intact after deployment work: `106,496` bytes, SHA-256 `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`, `PRAGMA integrity_check == ok`, `9` tables.
- **Secret-Free Packaging (`biconnect-release.tar.gz`):** Packed `287` runtime/deploy files (`1.14` MB), `forbidden_files=0`. Zero `.private/*`, `.env`, `backend/.env`, `*.sqlite*`, SSH keys, or workstation scratch files were included or uploaded (`FORBIDDEN_UPLOADED_COUNT=0`, `/opt/biconnect/current/.private` count `= 0`). Git check (`git ls-files .private "*.env" "*.sqlite*"`) returned zero tracked secret/DB files.

---

## 2. Files Changed in This Pass

1. [`deploy/scripts/bootstrap_vps.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/bootstrap_vps.sh#L39-L46)
   - Installs `rsync` and Ubuntu prerequisites (`python3.12-venv`, `sqlite3`, `nginx`, `ufw`, `fail2ban`, `logrotate`), creates `biconnect` system user, creates `/opt/biconnect/venv`, configures UFW + SSH hardening + Fail2ban.
   - Updated directory permissions to `chmod 0751` on `/opt/biconnect` and `/opt/biconnect/releases` (traverse-only for `www-data` without directory listing) while keeping `/var/lib/biconnect` and `/var/log/biconnect` strictly `0750` and `/etc/biconnect` & `/var/backups/biconnect` strictly `0700`.
2. [`deploy/scripts/deploy_release.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/deploy_release.sh#L39-L50)
   - Enforces expanded `rsync --exclude` rules blocking `.git`, `.venv`, `node_modules`, `*.bak*`, `*.log`, `*.sqlite*`, `.private`, `.env`, `backend/.env`, and `scratch`.
   - Applies least-privilege release permissions resolving the Nginx HTTP `500` `Permission denied` defect: `chmod 0751` on release root `${TARGET_DIR}`, `chmod 0700` on `${TARGET_DIR}/.private`, `chmod 0750` on `${TARGET_DIR}/backend`, `chmod 0755` on `${TARGET_DIR}/admin-dashboard`, and `chmod -R u+rwX,go=rX` on `${TARGET_DIR}/admin-dashboard/dist`.
3. [`deploy/vps.safe-staging.env.example`](file:///C:/Users/CYBORG/BiConnect/deploy/vps.safe-staging.env.example)
   - Non-commercial safe-staging template (`BICONNECT_STOP_SALE_ENABLED=true`, WhatsApp `MOCK`, DOKU `sandbox` + disabled, Ruijie `mock` + mutations disabled, local agent disabled). Live VPS `/etc/biconnect/biconnect.env` (`0600 root:root`) uses VPS-locally generated random secrets and random PBKDF2-SHA256 admin hash (`pbkdf2_sha256$600000$...`).
4. [`deploy/cloudflared/config.yml.example`](file:///C:/Users/CYBORG/BiConnect/deploy/cloudflared/config.yml.example#L33-L52)
   - Added defense-in-depth `cloudflared` ingress rule `#0` (`hostname: api.biconnect.id`, `path: ^/admin(/.*)?$`, `service: http_status:404`) so `/admin` routes never reach `127.0.0.1:8792` via the public API origin even before edge WAF evaluation. Validated with `cloudflared tunnel ingress validate` (`OK`) and `dry_run_ubuntu_vps.py` (`14/14 CHECKS PASSED`).

---

## 3. Live VPS Baseline & Security Posture (`139.190.99.196`)

- **SSH Identity & Auth:** Authenticated non-interactively via `ssh-agent` + `C:\Users\CYBORG\.ssh\biconnect_ed25519` (`SHA256:Wg95Kukna20bWiwqn6VL8mzH8IWq5eOa9yGtNku8wjY`), `StrictHostKeyChecking=yes` matching host key `SHA256:+yYcSnIzB3PxmBDHTgcT1qRYU7cItVFz7Y8CbVgFwTI`, user `biconnectadmin` (with `sudo`).
- **OS & Resources (Observed Live):**
  - Hostname: `BiConnect`, OS: Ubuntu 24.04.4 LTS (`Linux 6.8.0-111-generic x86_64`), 2 vCPU, `Asia/Jakarta (WIB, +0700)`.
  - Memory (`free -m`): `3915` MiB total, `544` MiB used, `2088` MiB free, `1536` MiB buff/cache, `3371` MiB available (`0` swap).
  - Disk (`df -h /`): `/dev/sda1` `58G` size, `2.9G` used (`5%`), `55G` available.
- **UFW Firewall (`ufw status verbose`):** `Status: active`, `Default: deny (incoming), allow (outgoing)`, allowing inbound `22/tcp (OpenSSH)` IPv4 & IPv6 only.
- **Listening Sockets (`ss -tulpn`):**
  - `0.0.0.0:22` & `[::]:22` (`sshd`)
  - `127.0.0.1:8792` (`uvicorn` FastAPI backend — loopback only)
  - `127.0.0.1:8793` (`nginx` Admin SPA + `/api/admin/` proxy — loopback only)
  - `127.0.0.53:53` & `127.0.0.54:53` (`systemd-resolve` local DNS stub)

---

## 4. Nginx & Effective `www-data` Permission Verification

Resolved previous Nginx HTTP `500` error (`stat() "/opt/biconnect/current/admin-dashboard/dist/index.html" failed (13: Permission denied)` caused by `0750` on `/opt/biconnect`):

- **Filesystem Modes Verified via `stat`:**
  - `751 biconnect:biconnect /opt/biconnect`
  - `751 biconnect:biconnect /opt/biconnect/releases`
  - `751 biconnect:biconnect /opt/biconnect/current/`
  - `700 biconnect:biconnect /opt/biconnect/current/.private` *(empty, `0` files)*
  - `750 biconnect:biconnect /opt/biconnect/current/backend`
  - `755 biconnect:biconnect /opt/biconnect/current/admin-dashboard`
  - `755 biconnect:biconnect /opt/biconnect/current/admin-dashboard/dist`
  - `644 biconnect:biconnect /opt/biconnect/current/admin-dashboard/dist/index.html`
  - `700 root:root /etc/biconnect`, `600 root:root /etc/biconnect/biconnect.env`
  - `750 biconnect:biconnect /var/lib/biconnect`, `750 biconnect:biconnect /var/log/biconnect`, `700 root:root /var/backups/biconnect`
- **Effective `sudo -u www-data` Isolation Checks:**
  - `WWW_DATA_READ_INDEX_HTML=PASS`
  - `WWW_DATA_NO_LIST_BASE=PASS`
  - `WWW_DATA_NO_LIST_RELEASE=PASS`
  - `WWW_DATA_NO_ACCESS_PRIVATE=PASS`
  - `WWW_DATA_NO_ACCESS_BACKEND=PASS`
  - `WWW_DATA_NO_READ_ENV=PASS`
  - `WWW_DATA_NO_ACCESS_VAR_LIB=PASS`

---

## 5. HTTP, Systemd Service & Safe-Staging Verification

- **Admin Dashboard via Nginx (`http://127.0.0.1:8793`):**
  - `GET /` -> `HTTP/1.1 200 OK` (`Content-Length: 515`, `<title>BiConnect Admin — Operasional Hotspot</title>`, security headers `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Content-Security-Policy`, `Permissions-Policy`)
  - `GET /login` (SPA fallback) -> `200`
  - `GET /api/admin/me` (proxied to `127.0.0.1:8792/admin/me`) -> `401` (auth required)
- **FastAPI Backend (`http://127.0.0.1:8792`):**
  - `GET /health` -> `200` (`{"status":"ok"}`)
  - `GET /ready` -> `200` (`{"status":"ready","checks":{"vault_sqlite":"ok","production_config":"ok","ai_controller_mode":"DRY_RUN"}}`)
  - `GET /packages` -> `200` (`8` packages; `1HARI_5GB` verified at `11000` IDR)
  - `GET /docs` -> `404`, `GET /openapi.json` -> `404`
  - `GET /admin/me` (direct without proxy/auth) -> `403`
  - `POST /orders` (`1HARI_5GB`, `6281234567890`) -> `503` (`{"detail":"Voucher sales temporarily paused by operator stop-sale switch"}`)
- **Systemd Services, Restart Stability & Resource Usage:**
  - Controlled `systemctl restart biconnect-backend biconnect-worker` transitioned PIDs cleanly (`backend: 16674 -> 16751`, `worker: 16680 -> 16752`) with `NRestarts=0`.
  - `biconnect-backend`: `active (running)`, `MemoryCurrent=73658368` (`~70.2` MiB vs `536870912` / `512` MiB limit), `NRestarts=0`
  - `biconnect-worker`: `active (running)`, `MemoryCurrent=27492352` (`~26.2` MiB vs `268435456` / `256` MiB limit), `NRestarts=0`
  - `nginx`: `active (running)`, `MemoryCurrent=3297280` (`~3.1` MiB)
  - `fail2ban`: `active (running)`, `MemoryCurrent=23453696` (`~22.4` MiB)
  - `journalctl` output confirmed clean worker startup (`env=production, wa_mode=MOCK`), graceful `SIGTERM` shutdown, `GET /health 200`, `GET /ready 200`, and zero secret leakage.
- **Safe-Staging Runtime Flags (`Settings(_env_file="/etc/biconnect/biconnect.env")`):**
  - `environment=production`, `stop_sale_enabled=True`, `readiness_ok=True`, `issues=[]`
  - `doku_mode=sandbox`, `doku_production_enabled=False`, `doku_checkout_enabled=False`, `doku_snap_enabled=False`
  - `api_co_id_mode=MOCK`, `api_co_id_native_enabled=False`
  - `ruijie_mode=mock`, `ruijie_production_enabled=False`, `ruijie_open_api_readonly_enabled=False`, `ruijie_voucher_unbind_enabled=False`
  - `local_agent_enabled=False` (`ai_controller_mode=DRY_RUN` observer-only reported by `/ready`)

---

## 6. SQLite Integrity, Backup/Restore & Atomic Rollback Verification

- **VPS SQLite Databases (`/var/lib/biconnect/`, cleanly initialized on VPS — zero customer data):**
  - `/var/lib/biconnect/customer_vault.sqlite`: `184,320` bytes, SHA-256 `53b0d61202a339864e039e0574a87d89d82032e9729340e86cda5d0442653d48`, `journal_mode=wal`, `PRAGMA integrity_check=ok`, `14` tables, `orders=0`, `vouchers=0`.
  - `/var/lib/biconnect/sqlalchemy_admin.sqlite`: `581,632` bytes, SHA-256 `8a847ef58e14deb8485798f788c6a1008e2ff576257a70a0e5a50e145910a0da`, `journal_mode=delete`, `PRAGMA integrity_check=ok`, `39` tables.
- **Online Backup & Isolated Restore:**
  - `backup_sqlite.sh` created `/var/backups/biconnect/customer_vault_20261110_113751.sqlite.gz` (`3,151` bytes, `0600 root:root`, SHA-256 `6463b3c9fe7ee761d0dda03a051cefb7ca37fd752619079e92a3f5660d118923`).
  - `verify_restore_sqlite.sh` verified SHA-256 checksum (`OK`), decompressed into an isolated temp directory, and confirmed `VERIFIED RESTORE: integrity=ok, tables=14, orders=0, vouchers=0` without modifying live `/var/lib/biconnect/customer_vault.sqlite`.
- **Atomic Release Rollback Verification:**
  - Executed `rollback.sh`: switched `/opt/biconnect/current` -> `/opt/biconnect/releases/v2026.11.10-safe-staging-r2`, restarted backend & worker, passed `healthcheck.sh`, and confirmed `http://127.0.0.1:8792/health -> 200`, `http://127.0.0.1:8792/ready -> 200`, `http://127.0.0.1:8793/ -> 200`.
  - Re-activated `/opt/biconnect/releases/v2026.11.10-safe-staging` via `deploy_release.sh` (with `/opt/biconnect/previous -> /opt/biconnect/releases/v2026.11.10-safe-staging-r2`), confirming `http://127.0.0.1:8793/ -> 200` and `VAULT_ORDERS_PRE=0`, `VAULT_ORDERS_POST=0`.

---

## 7. Cloudflare Status & Remaining External Blockers

- **Cloudflare Preparation Status (`BLOCKED` at external domain registration, credentials & operator authorization):**
  - **Official `cloudflared` Installed on VPS:** Installed `cloudflared version 2026.10.7 (built 2026-10-30-17:05 UTC)` (`amd64`, `/usr/local/bin/cloudflared`) via Cloudflare's signed APT repo (`https://pkg.cloudflare.com/cloudflare-main.gpg`).
  - **Hardened Ingress Template Validated:** `/etc/cloudflared/config.yml.template` (`0644 root:root`) validated via `cloudflared tunnel ingress validate` (`OK`), matching rule `#0` (`api.biconnect.id` `^/admin(/.*)?$` -> `http_status:404`), `#1` (`api.biconnect.id` -> `http://127.0.0.1:8792`), `#2` (`admin.biconnect.id` -> `http://127.0.0.1:8793`), and `#3` (`http_status:404`). Webhook signature fail-closed checks (`403` invalid WA signature, `503` unconfigured DOKU Checkout/SNAP) passed on loopback (`VAULT_COUNTS=0|0|0`).
  - **Authoritative DNS / Domain Status:** `biconnect.id` returns `HTTP 404` (`"Domain Not Found"`) on PANDI `.id` RDAP (`https://rdap.pandi.id/rdap/domain/biconnect.id`) and `NXDOMAIN` (`flags: qr rd ra ad`, authority `id. SOA b.dns.id. hostmaster.pandi.id.`) on `1.1.1.1` / `8.8.8.8`; `api.biconnect.id` and `admin.biconnect.id` return `NXDOMAIN`. No `cert.pem` or Cloudflare credentials exist on workstation or VPS (`CERT_PEM_COUNT=0`).
  - See full details in [`BICONNECT_CLOUDFLARE_VERIFICATION_REPORT.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_CLOUDFLARE_VERIFICATION_REPORT.md) and the subsequent canonical domain correction (`biconnect.click` active under Cloudflare `heidi.ns.cloudflare.com` / `joaquin.ns.cloudflare.com`, updated VPS `/etc/cloudflared/config.yml.template` & Nginx `server_name admin.biconnect.click`, validated `10/10` E2E & `14/14` dry-run) in [`BICONNECT_DOMAIN_CORRECTION_AND_CLOUDFLARE_READINESS.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_DOMAIN_CORRECTION_AND_CLOUDFLARE_READINESS.md).
- **Remaining External / Go-Live Gates:**
  1. Cloudflare `cloudflared tunnel login` authentication on VPS for the active `biconnect.click` zone, Named Tunnel creation/reuse & routing (`api.biconnect.click`, `admin.biconnect.click`), and Cloudflare Zero Trust Access policy on `admin.biconnect.click` prior to public exposure.
  2. Explicit operator commercial authorization & credential configuration before disabling `BICONNECT_STOP_SALE_ENABLED=true`, enabling DOKU Production, switching WhatsApp to `LIVE`, or authorizing Ruijie Open API / hardware connectivity.

---

## 8. Final Acceptance Summary

| Check | Status |
|---|---|
| `SSH_STATUS` | `PASS` |
| `VPS_BOOTSTRAP` | `PASS` |
| `RELEASE_DEPLOYMENT` | `PASS` |
| `BACKEND_SYSTEMD` | `PASS` |
| `WORKER_SYSTEMD` | `PASS` |
| `NGINX_STATUS` | `PASS` |
| `ADMIN_DASHBOARD_HTTP` | `PASS` |
| `API_HEALTH` | `PASS` |
| `API_READINESS` | `PASS` |
| `SQLITE_INTEGRITY` | `PASS` |
| `BACKUP_RESTORE` | `PASS` |
| `ROLLBACK` | `PASS` |
| `STOP_SALE` | `PASS` |
| `SECURITY_GATES` | `PASS` |
| `CLOUDFLARE` | `BLOCKED` |
| `REMAINING_BLOCKERS` | Cloudflare Tunnel login/DNS routing + Zero Trust (`EXTERNAL_ACCESS_REQUIRED`) and explicit operator commercial Go-Live approval (`STOP_SALE=true` remains active) |
| `FINAL_VERDICT` | `PASS_SAFE_STAGING_DEPLOYED_AND_VERIFIED` |
