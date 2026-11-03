# BiConnect — Environment & Secrets Reference Guide (v1.0.0-RC1)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Document Version:** 1.0.0-RC1  
**Target:** Infrastructure Architects & Security Operations  
**Date:** 2026-11-02  

---

## 1. Environment Variable Reference

Every configuration variable within BiConnect is strongly typed and validated through `pydantic-settings` (`Settings` class in `backend/app/core/config.py`).

### 1.1 Core & Infrastructure Variables

| Variable Name | Type | Default | Description |
|---|---|---|---|
| `BICONNECT_ENVIRONMENT` | String | `development` | Target environment: `development`, `staging`, `production`. Enforces strict validation in production. |
| `BICONNECT_APP_NAME` | String | `BiConnect Production Gateway` | Application identity string used in API documentation and logs. |
| `BICONNECT_DEBUG` | Boolean | `false` | Enables verbose stack traces and debug logging. **Must be false in production**. |
| `DATABASE_URL` | SecretStr | *Required* | PostgreSQL connection string: `postgresql+psycopg://user:pass@host:port/dbname`. |
| `HOST` | String | `0.0.0.0` | Container network interface binding. |
| `PORT` | Integer | `8000` | HTTP service port binding. |

### 1.2 Cryptographic & Security Keys

| Variable Name | Type | Length / Format | Description |
|---|---|---|---|
| `BICONNECT_SECRET_KEY` | SecretStr | >= 32 chars (URL-safe) | Cryptographic salt and secret used for JWT signing and session validation. |
| `BICONNECT_ENCRYPTION_KEY`| SecretStr | 44 chars (Base64) | 32-byte Fernet symmetric key for encrypting async message queues. |
| `BICONNECT_ADMIN_PASSWORD_HASH`| SecretStr | 60 chars (Bcrypt) | Blowfish/Bcrypt hash of initial superadmin password for dashboard access. |

### 1.3 WhatsApp Business API (API.CO.ID)

| Variable Name | Type | Allowed Values | Description |
|---|---|---|---|
| `API_CO_ID_MODE` | String | `MOCK`, `STANDBY`, `LIVE` | WhatsApp engine mode. Use `STANDBY` when awaiting testing; `LIVE` for active outbound. |
| `API_CO_ID_NATIVE_ENABLED` | Boolean | `true`, `false` | Enables native interactive message renderer (List & Reply Buttons). |
| `API_CO_ID_NATIVE_WEBHOOK_MODE` | String | `OFF`, `LIVE` | Controls webhook reception. Must be `LIVE` during active production. |
| `API_CO_ID_TOKEN` | SecretStr | JWT String | Bearer token issued by API.CO.ID portal for dispatching messages. |
| `API_CO_ID_WEBHOOK_SECRET` | SecretStr | String (>= 16 chars) | Shared secret used to verify `X-Hub-Signature-256` HMAC on inbound webhooks. |
| `API_CO_ID_META_PHONE_NUMBER_ID` | String | Numeric ID | Official Meta Graph Phone Number ID linked to WhatsApp Business Account. |
| `BICONNECT_OFFICIAL_SENDER_PHONE`| String | E.164 (e.g. `628***4667`) | Registered business phone number sending outbound WhatsApp messages. |
| `BICONNECT_AUTHORIZED_TESTERS` | String | Comma-separated E.164 | Whitelist of test numbers permitted during pilot sessions. |

### 1.4 Ruijie Cloud Open API Boundary

| Variable Name | Type | Allowed Values | Description |
|---|---|---|---|
| `RUIJIE_MODE` | String | `mock`, `live` | Default `mock`. Set to `live` **only** after receiving formal vendor credentials. |
| `RUIJIE_BASE_URL` | String | URL | Ruijie Cloud OpenAPI endpoint (e.g. `https://cloud-as.ruijienetworks.com`). |
| `RUIJIE_APP_ID` | SecretStr | String | Client App ID provisioned by Ruijie Partner Portal. |
| `RUIJIE_APP_SECRET` | SecretStr | String | Secret key provisioned by Ruijie Partner Portal. |
| `RUIJIE_TENANT_ID` | String | UUID / ID | Multi-tenant organization identifier in Ruijie Cloud. |
| `RUIJIE_NETWORK_ID` | String | UUID / ID | Target Wi-Fi network group / SSID group identifier. |

### 1.5 Payment Gateways

| Variable Name | Type | Allowed Values | Description |
|---|---|---|---|
| `DOKU_ENVIRONMENT` | String | `sandbox`, `production` | DOKU merchant mode. |
| `DOKU_CLIENT_ID` | SecretStr | String | DOKU merchant Client ID. |
| `DOKU_SHARED_KEY` | SecretStr | String | Shared cryptographic secret used for DOKU notification HMAC validation. |
| `MIDTRANS_ENABLED` | Boolean | `false` (Strict Default) | Enforces fail-closed isolation of Midtrans payment gateway during non-production. |

---

## 2. Secrets Management & Rotation Procedure

### 2.1 Webhook Signing Secret Rotation (Zero-Downtime)
1. Add new secret on API.CO.ID webhook portal as primary.
2. Update `API_CO_ID_WEBHOOK_SECRET` in `deploy/production.env`.
3. Reload backend container:
   ```bash
   docker compose -f deploy/docker-compose.prod.yaml restart backend
   ```
4. Verify inbound test message signature passes with HTTP 200.

### 2.2 Database Password Rotation
1. Update password in PostgreSQL engine via `ALTER USER biconnect_prod WITH PASSWORD 'new_password';`.
2. Update `POSTGRES_PASSWORD` and `DATABASE_URL` in `deploy/production.env`.
3. Restart backend service:
   ```bash
   docker compose -f deploy/docker-compose.prod.yaml restart backend
   ```
4. Confirm healthcheck returns status OK: `curl -f http://localhost:8000/health`.

### 2.3 Fernet Queue Encryption Key Rotation
When rotating `BICONNECT_ENCRYPTION_KEY`:
1. Ensure all pending messages in async queues have been flushed or dispatched.
2. Generate new key: `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
3. Update `BICONNECT_ENCRYPTION_KEY` in environment.
4. Restart application.

