# BICONNECT — PRODUCTION DEPLOYMENT PACKAGE SPECIFICATION

**Target Host:** Biznet Gio NEO Lite (`2 vCPU`, `4 GB RAM`, `60 GB SSD`, Ubuntu 24.04 LTS)  
**Target Service Topology:** Loopback `systemd` services (`127.0.0.1:8792` FastAPI + standalone Python outbox worker) + Nginx Admin Loopback (`127.0.0.1:8793`) + outbound-only Cloudflare Named Tunnel (`api.biconnect.click`, `admin.biconnect.click`).

---

## 1. Deployment Artifacts Manifest

### 1.1 Environment & Dependency Templates
| File | VPS Destination | Purpose & Guarantees |
| :--- | :--- | :--- |
| `deploy/vps.env.example` | `/etc/biconnect/biconnect.env` (`chmod 0600 root:root`) | Authoritative Ubuntu 24.04 env template (`BICONNECT_HOST=127.0.0.1`, `BICONNECT_PORT=8792`, `BICONNECT_EMBEDDED_WORKER=false`, SQLite WAL path `/var/lib/biconnect/customer_vault.sqlite`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_DOKU_PRODUCTION_ENABLED=false`, `BICONNECT_STOP_SALE_ENABLED=false`). |
| `backend/requirements.txt` | `/opt/biconnect/venv` | Strictly pinned (`==`) 9 backend dependencies: `fastapi==0.162.0`, `pydantic==2.14.1`, `pydantic-settings==2.16.1`, `uvicorn[standard]==0.54.0`, `SQLAlchemy==2.0.55`, `psycopg[binary]==3.3.6`, `alembic==1.20.1`, `cryptography==50.0.2`, `httpx==0.28.1`. Verified with `pip check` -> `No broken requirements found.` |

### 1.2 Systemd Units & Log Rotation
| File | VPS Destination | Hardening & Resource Profile |
| :--- | :--- | :--- |
| `deploy/systemd/biconnect-backend.service` | `/etc/systemd/system/biconnect-backend.service` | Runs as unprivileged user `biconnect`; executes `uvicorn app.main:app --host 127.0.0.1 --port 8792 --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1 --timeout-keep-alive 30`; `MemoryMax=512M`, `CPUQuota=120%`, `ProtectSystem=strict`, `ProtectHome=yes`, `NoNewPrivileges=yes`, `PrivateTmp=yes`, `ReadWritePaths=/var/lib/biconnect /var/log/biconnect /opt/biconnect/current/.private`. |
| `deploy/systemd/biconnect-worker.service` | `/etc/systemd/system/biconnect-worker.service` | Runs `backend/scripts/run_biconnect_worker.py` (`Requires=biconnect-backend.service`); `MemoryMax=256M`, `CPUQuota=40%`, same `ProtectSystem=strict` / `ProtectHome=yes` sandboxing. |
| `deploy/logrotate/biconnect` | `/etc/logrotate.d/biconnect` | Daily rotation, 14 archives compressed, `copytruncate`, `0640 biconnect biconnect`. |

### 1.3 Reverse Proxy & Public Ingress
| File | VPS Destination | Routing & Access Boundary |
| :--- | :--- | :--- |
| `deploy/nginx/biconnect-admin.conf` | `/etc/nginx/sites-available/biconnect-admin.conf` | Listens strictly on `127.0.0.1:8793`; serves `/opt/biconnect/current/admin-dashboard/dist`; proxies `/api/admin/*` -> `http://127.0.0.1:8792/admin/$1$is_args$args` with `X-Forwarded-Proto https`; enforces CSP (`frame-ancestors 'none'`), `X-Frame-Options DENY`, `X-Content-Type-Options nosniff`, `Cache-Control no-store`. |
| `deploy/cloudflared/config.yml.example` | `/etc/cloudflared/config.yml` | Terminates HTTPS at Cloudflare edge via outbound-only Named Tunnel: `api.biconnect.click` -> `http://127.0.0.1:8792` (with ingress rule `#0` blocking `/admin*` -> `404`), `admin.biconnect.click` -> `http://127.0.0.1:8793`. Keeps webhook paths accessible on `api.biconnect.click` while placing Cloudflare Zero Trust Access + WAF `/admin*` block on public `api.biconnect.click`. |

### 1.4 Automation, Backup & Verification Scripts (8 Linux LF Shell Scripts + Dry-Run Harness)
| Script | Purpose | Validation Status |
| :--- | :--- | :--- |
| `deploy/scripts/bootstrap_vps.sh` | Idempotent Ubuntu 24.04 package install, `biconnect` system user, `/opt/biconnect`, `/var/lib/biconnect`, `/etc/biconnect`, `/var/backups/biconnect`, UFW (`deny incoming` + `OpenSSH` only), Ed25519 SSH hardening, `fail2ban`. | Pure LF + `bash -n` PASS |
| `deploy/scripts/deploy_release.sh` | Rsync release into `/opt/biconnect/releases/<tag>`, pip install, `compileall`, atomic `current` & `previous` symlink switch, unit & nginx install, restart, auto-rollback on failed `healthcheck.sh`. | Pure LF + `bash -n` PASS |
| `deploy/scripts/healthcheck.sh` | Verifies `systemctl is-active biconnect-backend biconnect-worker`, HTTP `GET /health` -> `"ok"`, `GET /ready` -> `"ready"`, disk & RAM stats. | Pure LF + `bash -n` PASS |
| `deploy/scripts/rollback.sh` | Reverts `/opt/biconnect/current` to `/opt/biconnect/previous`, reinstalls prior unit files, restarts services, runs `healthcheck.sh` without mutating `/var/lib/biconnect/customer_vault.sqlite`. | Pure LF + `bash -n` PASS |
| `deploy/scripts/backup_sqlite.sh` | Online WAL-safe `sqlite3.Connection.backup()`, verifies `PRAGMA integrity_check == ok`, `gzip`, `chmod 0600`, generates `.sha256`, prunes archives older than `RETENTION_DAYS` (14). | Pure LF + `bash -n` PASS |
| `deploy/scripts/verify_restore_sqlite.sh` | Verifies `.sha256`, decompresses to isolated `/tmp/biconnect_restore_verify_*`, asserts `PRAGMA integrity_check == ok`, required tables `customer_orders` & `customer_vouchers` present, prints row counts. | Pure LF + `bash -n` PASS |
| `deploy/scripts/backup.sh` & `restore.sh` | Legacy auxiliary scripts retained and checked for LF & syntax validity (`bash -n`). | Pure LF + `bash -n` PASS |
| `deploy/scripts/dry_run_ubuntu_vps.py` | End-to-end automated dry-run harness verifying LF endings, `bash -n`, env template keys, `validate_production_readiness()`, pinned requirements, isolated WAL DB (`14` tables), `/health`, `/ready`, backup+restore SHA-256, worker tick, nginx/cloudflared config, frontend `dist/index.html`, and rollback. | `14/14 CHECKS PASSED` (exit code 0) |

### 1.5 Optional Local Site Probe Package (`local_agent/`)
Contains `__init__.py`, `adapters.py`, `queue_store.py` (SQLite max 500 items), `agent.py`, `biconnect-local-agent.service`, and `README.md`. Decoupled from commercial voucher sales; outbound HTTPS HMAC-SHA256 only.

---

## 2. Host Sizing Justification (2 vCPU / 4 GB RAM / 60 GB SSD)

Observed representative concurrency benchmark (`backend/scripts/benchmark_workload.py`):
- Baseline process RSS: `103.9 MB` -> post-concurrency RSS: `109.8 MB` (`+5.9 MB`).
- Total configured service `MemoryMax` ceiling (`512 MB` backend + `256 MB` worker = `768 MB`) consumes under `20%` of the `4 GB` RAM host, leaving generous headroom for `cloudflared`, `nginx`, OS page cache for SQLite WAL, and periodic `sqlite3` backup jobs.
- Single Uvicorn worker (`--workers 1`) avoids SQLite write contention and in-memory rate-limit/session split-brain while achieving `201.0 rps` on WhatsApp webhooks and `42.7 rps` on full DOKU checkout/allocation transactions with `0` SQLite lock errors.
