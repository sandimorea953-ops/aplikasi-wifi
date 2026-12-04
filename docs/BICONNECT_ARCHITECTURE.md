# BICONNECT — SYSTEM ARCHITECTURE & INFRASTRUCTURE TOPOLOGY
## Master Production Architecture Reference

---

## 1. Executive Architecture Summary

BiConnect is an automated 24/7 prepaid hotspot voucher provisioning and customer self-service platform designed to operate autonomously from a Linux production VPS without requiring operator workstation uptime.

```mermaid
flowchart TD
    subgraph WAN [Public Internet & Ingress]
        CF[Cloudflare Edge DNS / Proxy / SSL]
        CFT[Cloudflare Tunnel daemon - cloudflared]
        CF -->|Encrypted Tunnel| CFT
    end

    subgraph VPS [Production Ubuntu VPS - 139.190.99.196]
        CFT -->|Proxy Pass localhost:8794| NGINX[Nginx Reverse Proxy]
        
        NGINX -->|/webhooks, /payments, /ready, /health| FASTAPI[FastAPI Backend - 127.0.0.1:8792]
        NGINX -->|Static Admin SPA & /admin API| ADMIN_SPA[Admin SPA / API - 127.0.0.1:8793]

        subgraph CoreApp [BiConnect Core Application]
            FASTAPI
            WORKER[Durable Outbox & Reminder Worker]
            AI_OBS[AI System Observer - DRY_RUN]
        end

        subgraph Storage [Persistent Storage & Security]
            VAULT[(Customer Vault SQLite\n/var/lib/biconnect/customer_vault.sqlite)]
            PILOT_DB[(Pilot SQLite\n/var/lib/biconnect/api-co-id-pilot.sqlite)]
            CONFIG[/etc/biconnect/biconnect.env\n0600 root:biconnect]
            PRIVATE[/opt/biconnect/shared/.private\n0700 biconnect:biconnect]
            EMERGENCY[/var/lib/biconnect/api-co-id-pilot.stop]
        end

        FASTAPI <-->|AES-256-GCM / SQL| VAULT
        FASTAPI <-->|HMAC Audit / Dedup| PILOT_DB
        WORKER <-->|Durable Outbox Pull / Heartbeat| VAULT
        WORKER <-->|Quota / Expiry Telemetry| PILOT_DB
        FASTAPI -.->|Read Only Config| CONFIG
        FASTAPI -.->|Key Material| PRIVATE
    end

    subgraph ExternalProviders [External Provider Ecosystem]
        APICO[API.CO.ID WhatsApp Gateway\nMeta Cloud API]
        DOKU[DOKU Payment Gateway\nQRIS Checkout]
        RUIJIE[Ruijie Cloud Open API\nHotspot Voucher Engine]
    end

    FASTAPI <-->|HMAC-SHA256 Webhooks / Outbox REST| APICO
    FASTAPI <-->|HMAC-SHA256 Notifications / Checkout| DOKU
    FASTAPI <-->|OAuth 2.0 / Voucher Sync / Device Unbind| RUIJIE
```

---

## 2. Infrastructure & Ingress Topology

### 2.1 Cloudflare Edge & Cloudflare Tunnel
- **Domain:** `biconnect.click`
  - Public API Ingress: `https://api.biconnect.click`
  - Admin Management Ingress: `https://admin.biconnect.click`
- **Tunnel Daemon:** `cloudflared.service` connects securely over outbound HTTPS/QUIC connections to Cloudflare Edge. Zero open inbound firewall ports on the host VPS.
- **SSL Termination:** Cloudflare Universal SSL terminates edge connections. Traffic from Cloudflare edge to VPS is encrypted over Cloudflare Tunnel.

### 2.2 Nginx Reverse Proxy
- **Listening Ports:**
  - `127.0.0.1:8794`: API Gateway routing to FastAPI (`127.0.0.1:8792`).
  - `127.0.0.1:8793`: Admin Dashboard SPA routing static Vite/React assets and proxying `/admin` endpoints.
- **Security Features:**
  - Rate limiting via `limit_req_zone` per source IP.
  - Strict security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Content-Security-Policy`.
  - Blocked access to dotfiles, private directories, and backup artifacts.

---

## 3. Application Services & Systemd Units

### 3.1 `biconnect-backend.service`
- **Binary:** Uvicorn ASGI server running FastAPI application `app.main:create_app()`.
- **User / Group:** `biconnect:biconnect` (Least privilege, non-root).
- **Execution Path:** `/opt/biconnect/current/backend`.
- **Environment:** Loaded from `/etc/biconnect/biconnect.env` (permissions `0600`).
- **Endpoints:**
  - `/health`: Liveness probe (HTTP 200).
  - `/ready`: Readiness probe checking SQLite vault, production config gates, and DRY_RUN mode.
  - `/packages`: Canonical 8-package catalog.
  - `/orders`: Order creation and status query.
  - `/payments/doku/notifications`: DOKU QRIS notification webhook.
  - `/webhooks/api-co-id/native`: Authentic API.CO.ID WhatsApp webhook callback.
  - `/admin/*`: Authenticated administrative operations and telemetry.

### 3.2 `biconnect-worker.service`
- **Binary:** Python daemon running `app.services.outbox_worker.BiConnectOutboxWorker`.
- **Functionality:**
  - Durable Outbox Polling: Scans `outbox_messages` for pending notifications (`VOUCHER_ISSUED`, `PAYMENT_REMINDER`, `FUP_REMINDER`, `EXPIRY_WARNING`).
  - Idempotent Message Delivery: Strict deduplication via `message_id` and unique delivery keys.
  - Rate-Limited Dispatch: Configurable delivery throttle preventing WhatsApp API rate limits.
  - Worker Heartbeat: Periodic updates to `worker_heartbeats` table in SQLite (`last_tick_epoch`, `status=OK`, `consecutive_errors=0`).
  - Poison Message Handling: Exponential backoff with dead-letter queue isolation after maximum retries.

---

## 4. Data Architecture & Persistence

### 4.1 Primary Customer Vault (`customer_vault.sqlite`)
- **Path:** `/var/lib/biconnect/customer_vault.sqlite`
- **Ownership:** `biconnect:biconnect`, mode `0640`.
- **Journal Mode:** SQLite WAL (`Write-Ahead Logging`) with `busy_timeout=10000`.
- **Key Tables:**
  - `customers`: Customer identifiers and masked phone numbers.
  - `orders`: Canonical order lifecycle records.
  - `vouchers`: Encrypted voucher codes (AES-256-GCM), package code, quota, duration, bound devices.
  - `payments`: DOKU/Midtrans transaction records, QRIS reservation IDs, payment status.
  - `outbox_messages`: Durable outbox queue for transactional messaging.
  - `worker_heartbeats`: Real-time operational telemetry of background workers.
  - `unbind_tickets`: Self-service device MAC unbinding requests and verification codes.
  - `bot_sessions`: State machine session context for customer WhatsApp chat flows.

### 4.2 Pilot Database (`api-co-id-pilot.sqlite`)
- **Path:** `/var/lib/biconnect/api-co-id-pilot.sqlite`
- **Function:** Tracks inbound WhatsApp webhook receipts, HMAC-SHA256 signatures, deduplication digests, and limited pilot outbound budget counters.

### 4.3 Backup & Disaster Recovery
- **Automated Backup:** `deploy/scripts/backup_sqlite.sh` executes transactional online SQLite `.backup` without locks or corruption risks.
- **Retention:** 14-day rolling retention of `.sqlite.gz` archives in `/var/backups/biconnect/`.
- **Verification Drill:** `deploy/scripts/verify_restore_sqlite.sh` validates SHA-256 checksums and performs `PRAGMA integrity_check;` inside an isolated temporary directory.

---

## 5. Security Architecture & Boundary Controls

1. **Zero Plaintext Credentials:** All voucher passwords, tokens, and sensitive customer data are encrypted at rest using AES-256-GCM authenticated encryption.
2. **Strict Production Safety Gates:**
   - `BICONNECT_STOP_SALE_ENABLED=true`: Blocks real financial voucher sales until explicit operator launch.
   - `BICONNECT_API_CO_ID_MODE=MOCK`: Prevents unintended live outbound WhatsApp broadcasts.
   - `BICONNECT_RUIJIE_MODE=mock`: Protects live Ruijie network hardware from test voucher mutations.
   - `BICONNECT_DOKU_PRODUCTION_ENABLED=false`: Directs payments to sandbox only.
3. **Emergency Stop Interlock:**
   - Physical kill-switch file: `/var/lib/biconnect/api-co-id-pilot.stop`.
   - When present, immediately disables WhatsApp outbound messaging and triggers HTTP 503 circuit-breaker.
4. **Least Privilege Execution:** All services execute under dedicated unprivileged system account `biconnect`. Sudo permissions are restricted to backup and deployment scripts via sudoers configuration.
