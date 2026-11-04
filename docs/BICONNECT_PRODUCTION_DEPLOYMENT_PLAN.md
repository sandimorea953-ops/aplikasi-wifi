# BICONNECT — PRODUCTION DEPLOYMENT PLAN & RUNBOOK

**Version:** 1.0.0-PROD-DEPLOY  
**Date:** 2026-11-04  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**DevOps Lead:** DevOps / Site Reliability Engineer  
**Baseline Git Commit:** [`3a00408`](file:///c:/Users/CYBORG/BiConnect)  

---

## 1. PRODUCTION INFRASTRUCTURE STACK

The BiConnect production deployment utilizes an isolated multi-container architecture defined in [`deploy/docker-compose.prod.yaml`](file:///c:/Users/CYBORG/BiConnect/deploy/docker-compose.prod.yaml):

```
┌────────────────────────────────────────────────────────┐
│                   INTERNET TRAFFIC                     │
└──────────────────────────┬─────────────────────────────┘
                           │ HTTPS (Ports 80 / 443)
                           ▼
┌────────────────────────────────────────────────────────┐
│ Caddy Reverse Proxy & TLS Gateway (biconnect-gateway)  │
│ - Automatic Let's Encrypt SSL                         │
│ - HTTP/3 QUIC Support                                  │
│ - Static Admin Dashboard & Public Web Assets           │
└──────────────────────────┬─────────────────────────────┘
                           │ Internal Docker Network (web)
                           ▼
┌────────────────────────────────────────────────────────┐
│ BiConnect FastAPI Application (biconnect-backend)      │
│ - 4 Uvicorn Workers supervised by Gunicorn             │
│ - API.CO.ID Native Webhook Ingress                     │
│ - DOKU Payment Callback Ingress                        │
│ - Background Reminder Scheduler Worker                 │
└──────────────────────────┬─────────────────────────────┘
                           │ Internal Docker Network (internal)
                           ▼
┌────────────────────────────────────────────────────────┐
│ PostgreSQL 17 Alpine Database (biconnect-postgres)     │
│ - ACID-compliant Persistent Storage                    │
│ - Automated Hourly pg_dump Backups                     │
│ - Connection Pooling                                   │
└────────────────────────────────────────────────────────┘
```

---

## 2. PRODUCTION ROLLOUT CHECKLIST

1. **DNS & Authoritative Ingress Domain:**
   - Provision a production DNS A record (e.g. `api.biconnect.id`) pointing to the production server IP.
   - Configure Cloudflare / Caddy with strict SSL encryption.
2. **PostgreSQL Migration Execution:**
   - Execute database migration from SQLite:
     ```bash
     python backend/scripts/migrate_customer_vault_to_postgres.py --url "postgresql+psycopg://user:pass@localhost:5432/biconnect_prod"
     ```
3. **Environment Configuration (`deploy/production.env`):**
   - Populate production API.CO.ID webhook secret, phone number ID, and access tokens.
   - Populate live DOKU merchant production credentials.
   - Configure admin credentials with PBKDF2 hash.
4. **Service Launch:**
   - Launch stack via Docker Compose:
     ```bash
     docker compose -f deploy/docker-compose.prod.yaml up -d
     ```
5. **Health & Readiness Verification:**
   - Probe `/health` endpoint (HTTP 200).
   - Probe `/webhooks/api-co-id/native` health status (HTTP 200).

