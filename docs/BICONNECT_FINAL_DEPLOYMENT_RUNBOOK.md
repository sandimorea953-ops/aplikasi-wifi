# BICONNECT — FINAL PRODUCTION DEPLOYMENT RUNBOOK

**Target Environment:** Linux VPS / Docker Host (Debian 12 / Ubuntu 24.04 LTS)  
**Stack Components:** FastAPI, Caddy Reverse Proxy, PostgreSQL 17, Redis / SQLite Vault, Cloudflare Tunnel / Public DNS  
**Configuration Reference:** `deploy/docker-compose.prod.yaml`  

---

## 1. PRE-DEPLOYMENT PREREQUISITES

1. **Domain & DNS:**
   - Ensure `api.biconnect.click` / `admin.biconnect.click` are routed via Cloudflare Named Tunnel (`biconnect.click` zone).
   - Alternatively, configure Cloudflare Named Tunnel using `cloudflared tunnel run <tunnel-name>`.
2. **Environment Configuration File (`deploy/production.env`):**
   ```bash
   BICONNECT_ENVIRONMENT=production
   ENVIRONMENT=production
   POSTGRES_USER=biconnect_prod
   POSTGRES_PASSWORD=<GENERATE_SECURE_PASSWORD_32_CHARS>
   POSTGRES_DB=biconnect_prod
   DATABASE_URL=postgresql+psycopg://biconnect_prod:<PASSWORD>@postgres:5432/biconnect_prod
   API_CO_ID_WEBHOOK_SECRET=<API_CO_ID_HMAC_SECRET>
   DOKU_CLIENT_ID=<DOKU_PRODUCTION_MALL_ID>
   DOKU_SHARED_KEY=<DOKU_PRODUCTION_SHARED_SECRET>
   BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false
   ADMIN_TOKEN=<GENERATE_SECURE_ADMIN_TOKEN_64_CHARS>
   ```

---

## 2. DATABASE INITIALIZATION & MIGRATION

1. **Initialize Production PostgreSQL Database:**
   ```bash
   docker compose -f deploy/docker-compose.prod.yaml up -d postgres
   ```
2. **Execute Schema Migration from SQLite Vault to PostgreSQL:**
   ```bash
   python backend/scripts/migrate_customer_vault_to_postgres.py \
       --sqlite-path .private/customer_vault.sqlite \
       --postgres-url "$DATABASE_URL" \
       --execute
   ```
3. **Verify PostgreSQL Parity:**
   ```bash
   BICONNECT_TEST_POSTGRES_URL="$DATABASE_URL" python -m unittest backend/tests/test_admin.py
   ```

---

## 3. DEPLOYING THE APPLICATION STACK

1. **Build and Launch Container Services:**
   ```bash
   docker compose -f deploy/docker-compose.prod.yaml up -d --build
   ```
2. **Verify Container Health:**
   ```bash
   docker compose -f deploy/docker-compose.prod.yaml ps
   ```
   Expected status:
   - `biconnect-postgres`: `Up (healthy)`
   - `biconnect-backend`: `Up (healthy)`
   - `biconnect-gateway`: `Up`

3. **Verify Public Endpoints:**
   ```bash
   curl -i https://api.biconnect.click/health
   # Expected: HTTP/2 200 {"status":"ok"}
   ```

---

## 4. PROVIDER WEBHOOK REGISTRATION

Update the API.CO.ID webhook endpoint URL to the permanent production URL:
```bash
curl -X PUT https://chat.api.co.id/api/v1/public/webhooks/cmvxo1zx2t39jjk9geiifegm2 \
  -H "Authorization: Bearer <API_KEY>" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://api.biconnect.click/webhooks/api-co-id/native",
    "is_active": true,
    "events": ["message.received", "message.sent", "message.delivered", "message.read"]
  }'
```

---

## 5. BACKUP & RESTORE PROCEDURES

### 5.1 Automated Daily SQLite / PostgreSQL Backup
```bash
# PostgreSQL Automated Dump
docker exec -t biconnect-postgres pg_dump -U biconnect_prod biconnect_prod | gzip > /var/backups/biconnect_$(date +%Y%m%d_%H%M%S).sql.gz

# SQLite Vault Backup
python backend/scripts/phase1_backup_and_audit.py
```

### 5.2 Disaster Recovery / Restore Procedure
```bash
# Restore PostgreSQL from Dump
gunzip -c /var/backups/biconnect_<TIMESTAMP>.sql.gz | docker exec -i biconnect-postgres psql -U biconnect_prod -d biconnect_prod
```

---

## 6. ROLLBACK PROCEDURE

If a critical fault is detected post-deployment:
1. Revert to previous Docker image or Git commit:
   ```bash
   git checkout 6626ad6
   docker compose -f deploy/docker-compose.prod.yaml up -d --build backend
   ```
2. Verify rollback health:
   ```bash
   curl -f http://127.0.0.1:8000/health
   ```
