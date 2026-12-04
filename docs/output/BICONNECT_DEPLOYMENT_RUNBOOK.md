# BICONNECT — UBUNTU 24.04 PRODUCTION DEPLOYMENT RUNBOOK

**Target Platform:** Ubuntu 24.04 LTS (`Biznet Gio NEO Lite: 2 vCPU, 4 GB RAM, 60 GB SSD`)  
**Safety Posture:** All remote VPS commands require active VPS provisioning and explicit operator authorization before execution. Default secrets start in safe sandbox (`BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_API_CO_ID_MODE=PILOT`, `BICONNECT_DOKU_PRODUCTION_ENABLED=false`).

---

## 1. Pre-Deployment Prerequisites (Operator Checklist)
1. Provision Ubuntu 24.04 LTS VPS on Biznet Gio NEO Lite with root/sudo SSH access via Ed25519 key.
2. Ensure domain `biconnect.click` is delegated to Cloudflare DNS for hostnames `api.biconnect.click` and `admin.biconnect.click`.
3. Build static frontend bundles before packaging release artifact:
   - `npm --prefix admin-dashboard run build` (`admin-dashboard/dist/index.html`)
   - `npm --prefix public-web run build` (`public-web/dist/index.html`)
4. Prepare high-entropy secrets offline:
   - `BICONNECT_VOUCHER_ENCRYPTION_KEY`: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `BICONNECT_VAULT_SECRET`: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `BICONNECT_ADMIN_PASSWORD_HASH`: PBKDF2-SHA256 hash (`hash_admin_password`) for `biconnect_ops`.

---

## 2. Phase 1 — Initial VPS Bootstrap (Run Once as `root`)

Transfer the release directory to `/tmp/biconnect-release` and execute:
```bash
sudo bash /tmp/biconnect-release/deploy/scripts/bootstrap_vps.sh
```
This idempotently:
- Installs `python3`, `python3-venv`, `python3-pip`, `sqlite3`, `nginx`, `logrotate`, `ufw`, `fail2ban`, `curl`, `ca-certificates`, `gnupg`.
- Creates system user `biconnect` (`/sbin/nologin`) and directory hierarchy `/opt/biconnect/releases`, `/var/lib/biconnect`, `/etc/biconnect` (`0700`), `/var/log/biconnect`, `/var/backups/biconnect` (`0700`).
- Enables UFW (`default deny incoming`, `allow OpenSSH`, **zero** direct public exposure on `8792` or `8793`).
- Applies SSH hardening (`/etc/ssh/sshd_config.d/99-biconnect-hardening.conf`: `PasswordAuthentication no`, `PubkeyAuthentication yes`, `MaxAuthTries 3`) and starts `fail2ban`.

---

## 3. Phase 2 — Configure `/etc/biconnect/biconnect.env`

Copy template and populate verified credentials:
```bash
sudo cp /tmp/biconnect-release/deploy/vps.env.example /etc/biconnect/biconnect.env
sudo chown root:root /etc/biconnect/biconnect.env
sudo chmod 0600 /etc/biconnect/biconnect.env
sudo nano /etc/biconnect/biconnect.env
```
Verify critical keys remain safe during initial VPS deployment:
- `BICONNECT_ENVIRONMENT=production`
- `BICONNECT_HOST=127.0.0.1` and `BICONNECT_PORT=8792`
- `BICONNECT_EMBEDDED_WORKER=false`
- `BICONNECT_VAULT_DB_PATH=/var/lib/biconnect/customer_vault.sqlite`
- `BICONNECT_SQLITE_WAL_ENABLED=true`
- `BICONNECT_DOKU_MODE=sandbox` & `BICONNECT_DOKU_PRODUCTION_ENABLED=false` (switch to production ONLY after completing `BICONNECT_DOKU_PRODUCTION_READINESS.md` & `BICONNECT_OPERATOR_APPROVAL_CHECKLIST.md`)
- `BICONNECT_API_CO_ID_MODE=PILOT` (until operator authorizes `LIVE`)
- `BICONNECT_RUIJIE_MODE=mock` & `BICONNECT_USE_VOUCHER_INVENTORY=true`

---

## 4. Phase 3 — Atomic Release Deployment & Service Activation

```bash
sudo bash /tmp/biconnect-release/deploy/scripts/deploy_release.sh "v2026.11.10-rc1" /tmp/biconnect-release
```
What `deploy_release.sh` verifies & activates:
1. Rsyncs release excluding `.git`, `.venv`, `node_modules`, `*.bak*`, `*.log`, and `.private/customer_vault.sqlite`.
2. Installs pinned Python packages (`requirements.txt`) into `/opt/biconnect/venv`.
3. Runs `python -m compileall -q /opt/biconnect/releases/<tag>/backend/app`.
4. Atomically updates `/opt/biconnect/previous` and `/opt/biconnect/current` symlinks.
5. Installs `biconnect-backend.service`, `biconnect-worker.service`, `/etc/logrotate.d/biconnect`, and `/etc/nginx/sites-enabled/biconnect-admin.conf` (`nginx -t && systemctl reload nginx`).
6. Restarts `biconnect-backend` and `biconnect-worker`.
7. Sleeps 2s and executes `deploy/scripts/healthcheck.sh`; automatically invokes `rollback.sh` if `/health` or `/ready` fails.

Manual verification on VPS:
```bash
sudo bash /opt/biconnect/current/deploy/scripts/healthcheck.sh
curl -s http://127.0.0.1:8792/health
curl -s http://127.0.0.1:8792/ready
```

---

## 5. Phase 4 — Cloudflare Named Tunnel & Zero Trust Access Setup

Execute **only with operator domain authorization**:
1. Install `cloudflared` (`curl` Cloudflare apt repo & `apt install cloudflared`).
2. Authenticate and create Named Tunnel:
   ```bash
   sudo cloudflared tunnel login
   sudo cloudflared tunnel create biconnect-prod
   sudo cloudflared tunnel route dns biconnect-prod api.biconnect.click
   sudo cloudflared tunnel route dns biconnect-prod admin.biconnect.click
   ```
3. Install `/etc/cloudflared/config.yml` based on `deploy/cloudflared/config.yml.example`:
   - `api.biconnect.click` -> `http://127.0.0.1:8792` (**No Cloudflare Access interactive login on webhook paths!** Add Cloudflare WAF rule blocking external `/admin*` on `api.biconnect.click`, alongside `cloudflared` ingress rule `#0`).
   - `admin.biconnect.click` -> `http://127.0.0.1:8793` (**Enforce Cloudflare Zero Trust Access Email/OTP/MFA policy** in Cloudflare Dashboard).
4. Start service: `sudo cloudflared service install && sudo systemctl enable --now cloudflared`.

---

## 6. Emergency Stop-Sale & Instant Rollback

- **Emergency Stop-Sale Switch (Halts new checkouts while preserving status/help lookups):**
  ```bash
  sudo sed -i 's/^BICONNECT_STOP_SALE_ENABLED=.*/BICONNECT_STOP_SALE_ENABLED=true/' /etc/biconnect/biconnect.env
  sudo systemctl restart biconnect-backend
  ```
- **Instant Application Release Rollback:**
  ```bash
  sudo bash /opt/biconnect/current/deploy/scripts/rollback.sh
  ```
- **Post-Deploy Automated Backup Cron (Recommended `/etc/cron.d/biconnect-backup`):**
  ```cron
  15 2 * * * root /opt/biconnect/current/deploy/scripts/backup_sqlite.sh >> /var/log/biconnect/backup.log 2>&1 && /opt/biconnect/current/deploy/scripts/verify_restore_sqlite.sh >> /var/log/biconnect/backup.log 2>&1
  ```
