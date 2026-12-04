# BICONNECT M18 — API.CO.ID CREDENTIAL ROTATION RUNBOOK

**Milestone:** M18 — WhatsApp Live Recovery & Operational Readiness  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Security Classification:** Highly Sensitive / Security Operation Runbook  
**Last Audited:** 2026-11-22  
**Status:** `RUNBOOK_READY — OPERATOR_AUTHORIZATION_PENDING`

---

## 1. Context & Credential Security Audit

### 1.1 Exposure History & Threat Model (BLK-04)
During initial project setup, a live API key (`apicoid_live_...`) was committed into early Git commit history. While the repository is currently private and access is restricted, standard cybersecurity hygiene mandates that **any secret ever committed to version control must be considered permanently compromised and rotated prior to commercial operations.**

### 1.2 Current Credential Footprint Audit

| Location / Surface | Credential Status | Storage Mechanism | Security Evaluation |
|---|---|---|---|
| **Local Developer Machine** | Absent / Mocked | `tests` use synthetic fixtures (`SecretStr("offline-api-key")`) | PASS (No plain secrets) |
| **Git Working Tree (Head)** | Clean | No hardcoded tokens in `app/`, `tests/`, or `.env.example` | PASS |
| **Production VPS Filesystem** | Active Standby | `/opt/biconnect/shared/.private/biconnect.env` (Permissions: `0600`, Owner: `biconnect:biconnect`) | PASS (Filesystem isolation) |
| **Legacy Credential File** | Redundant / Standby | `/etc/biconnect/api-co-id-api-key` (Permissions: `0600`) | PASS |
| **Backend Memory** | Protected | Pydantic `SecretStr` prevents accidental serialization in logs | PASS |
| **Outbox Worker** | Protected | Injects `Authorization: Bearer <SECRET>` only at HTTP client dispatch | PASS |
| **Systemd Environment** | Secure | `EnvironmentFile=/opt/biconnect/shared/.private/biconnect.env` | PASS |
| **HTTP Request Logs** | Redacted | Nginx and FastAPI logs redact Authorization headers and tokens | PASS |
| **Admin Dashboard UI** | Redacted | Never projects raw API keys or webhook signing secrets | PASS |

### 1.3 Strict Operational Constraint
> [!CAUTION]
> **DO NOT ROTATE OR REVOKE THE API KEY WITHOUT EXPLICIT OPERATOR AUTHORIZATION.**
> The current key is retained in safe standby mode while Meta Error 131031 is being appealed. Premature revocation will break synchronization with the provider portal. This runbook establishes the exact sequence to execute once operator authorization is granted.

---

## 2. Seven-Step Secure Credential Rotation Procedure

```
  [Step 1: Generate Key] ──> [Step 2: Stage on VPS (0600)] ──> [Step 3: Service Reload]
                                                                        │
  [Step 6: Confirm 401]  <── [Step 5: Revoke Old Key]    <── [Step 4: Non-Mutating Verify]
           │
  [Step 7: Final Sign-off]
```

### Step 1: Generate New API Key in Provider Portal
1. The operator logs in to the official API.CO.ID developer portal: `https://chat.api.co.id`
2. Navigate to **Pengaturan** (Settings) -> **API Keys** / **Integrasi**.
3. Click **Generate New Key** / **Buat Kunci API Baru**:
   - **Label:** `BiConnect-Production-V2`
   - **Scope:** Full Access (Send Messages, Webhooks, Conversations)
   - **IP Whitelist:** `139.190.99.196` (Production VPS IP, if supported)
4. Copy the generated key immediately into a secure password manager (e.g., Bitwarden / 1Password).
5. **DO NOT delete or disable the existing key yet.**

---

### Step 2: Stage New Key Securely on Production VPS
Execute via SSH using the authorized administrative account (`biconnectadmin`):

```bash
# 1. Connect to VPS
ssh biconnectadmin@139.190.99.196

# 2. Switch to biconnect user or use sudo to edit private environment
sudo nano /opt/biconnect/shared/.private/biconnect.env
```

Update the configuration entries:
```ini
BICONNECT_API_CO_ID_API_KEY="<PASTE_NEW_API_KEY_HERE>"
```

Also update the secondary secret file if referenced:
```bash
echo -n "<PASTE_NEW_API_KEY_HERE>" | sudo tee /etc/biconnect/api-co-id-api-key > /dev/null
sudo chmod 0600 /opt/biconnect/shared/.private/biconnect.env /etc/biconnect/api-co-id-api-key
sudo chown biconnect:biconnect /opt/biconnect/shared/.private/biconnect.env /etc/biconnect/api-co-id-api-key
```

Verify permissions:
```bash
sudo ls -l /opt/biconnect/shared/.private/biconnect.env /etc/biconnect/api-co-id-api-key
# Expected output: -rw------- 1 biconnect biconnect ...
```

---

### Step 3: Gracefully Reload Backend and Worker Services
Restart the systemd services to load the updated environment into application memory:

```bash
sudo systemctl restart biconnect-backend biconnect-worker

# Verify service health
sudo systemctl status biconnect-backend biconnect-worker --no-pager
```

Ensure both services report `Active: active (running)` with 0 failures.

---

### Step 4: Non-Mutating Authentication Verification
Perform a **read-only, non-mutating** API verification using the new credentials from the VPS. This verifies that the new key is active and authorized without dispatching any messages or altering customer state:

```bash
# Extract the active staged key securely into an ephemeral subshell variable (never logged)
NEW_KEY=$(sudo grep '^BICONNECT_API_CO_ID_API_KEY=' /opt/biconnect/shared/.private/biconnect.env | cut -d'=' -f2- | tr -d '"\r\n')

# Probe the read-only webhooks endpoint
curl -s -i -X GET "https://chat.api.co.id/api/v1/public/webhooks" \
  -H "Authorization: Bearer $NEW_KEY" \
  -H "Accept: application/json"
```

**Evaluation Gate:**
- If response is `HTTP/2 200 OK` or `HTTP/1.1 200 OK`: **Authentication Succeeded.** Proceed to Step 5.
- If response is `401 Unauthorized` or `403 Forbidden`: **STOP.** The new key is invalid or lacks necessary permissions. Do not revoke the old key. Proceed to Section 3 (Recovery).

---

### Step 5: Operator Revokes Old Compromised Credential
1. Operator returns to the API.CO.ID portal (`https://chat.api.co.id`).
2. Locate the old key previously labeled `BiConnect-FastAPI-Integration` (or matching the exposed prefix `apicoid_live_...`).
3. Click **Delete** / **Revoke** / **Nonaktifkan**.
4. Confirm deletion in the provider dialog.

---

### Step 6: Negative Verification Test (Confirm Revocation)
Prove conclusively that the old compromised key is permanently disabled:

```bash
# Test with old key string (or stored in temporary test variable OLD_KEY)
curl -s -o /dev/null -w "%{http_code}\n" -X GET "https://chat.api.co.id/api/v1/public/webhooks" \
  -H "Authorization: Bearer $OLD_KEY"
```

**Evaluation Gate:**
- Expected: **`401`** (or `403`).
- If the old key still returns `200 OK`, contact API.CO.ID support immediately. The rotation is incomplete until the old key returns 401.

---

### Step 7: Final Audit Trail & Sign-off
1. Record rotation completion in `/var/log/biconnect/security_audit.log`:
   ```bash
   echo "[$(date -u +'%Y-%m-%dT%H:%M:%SZ')] AUTH_ROTATION: API.CO.ID API key successfully rotated to BiConnect-Production-V2. Old key revoked (401 confirmed)." | sudo tee -a /var/log/biconnect/security_audit.log
   ```
2. Update `docs/BICONNECT_BLOCKER_REGISTER.md` moving `BLK-04` from `MITIGATED_PENDING_ROTATION` to `RESOLVED`.
3. Report success to the project lead.

---

## 3. Emergency Rollback & Recovery Procedures

If Step 4 fails (new key does not authenticate):
1. **Never reactivate a compromised key if an active security incident is occurring.**
2. If the old key is still valid and unrevoked:
   - Check for trailing whitespace, newline characters, or quoting issues in `/opt/biconnect/shared/.private/biconnect.env`.
   - Ensure the provider user account has active organization billing/subscription status.
3. If the new key remains defective:
   - Generate a secondary replacement key in the API.CO.ID portal.
   - Retest Step 4 with the secondary key.
4. If provider API is unreachable:
   - Maintain `BICONNECT_API_CO_ID_MODE=MOCK` and leave emergency stop active.
   - Verify network egress from VPS: `curl -I https://chat.api.co.id`.

---

## 4. Webhook Secret Rotation (Companion Procedure)

If the webhook signing secret (`BICONNECT_API_CO_ID_WEBHOOK_SECRET`) also requires rotation:
1. In API.CO.ID dashboard, open Webhook configuration for `https://api.biconnect.click/webhooks/api-co-id/native`.
2. Generate / set a new 32+ character high-entropy hex secret:
   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```
3. Update `BICONNECT_API_CO_ID_WEBHOOK_SECRET="<NEW_SECRET>"` in `/opt/biconnect/shared/.private/biconnect.env`.
4. Update the secret in the API.CO.ID portal webhook settings and click **Save**.
5. Restart `biconnect-backend`: `sudo systemctl restart biconnect-backend`.
6. Verify synthetic webhook test passes HMAC-SHA256 signature verification.
