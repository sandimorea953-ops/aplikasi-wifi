# BICONNECT — DOKU SANDBOX SETUP & CONFIGURATION GUIDE

**Document Version:** 1.0.0-PROD  
**Target Audience:** SRE, DevOps, Backend Integration Engineers  
**Date:** 2026-11-07  
**Workspace:** `C:\Users\CYBORG\BiConnect`  

---

## 1. PREREQUISITES & CREDENTIALS RETRIEVAL

To configure BiConnect in the DOKU Sandbox environment:

1. **Register DOKU Sandbox Account:**
   - Access the DOKU Sandbox Back Office: `https://sandbox.doku.com`
   - Log in with merchant credentials.
2. **Retrieve Checkout Credentials:**
   - Navigate to: **Settings** -> **Integration** -> **API Credentials**.
   - Note down:
     - `Client ID` (Merchant ID)
     - `Secret Key` (HMAC SHA-256 Shared Secret)
3. **Retrieve / Generate SNAP Open API Credentials:**
   - Navigate to: **Settings** -> **SNAP Open API**.
   - Note down:
     - `Client ID` (Partner ID)
     - `Client Secret` (Symmetric HMAC-SHA512 Secret)
   - Generate RSA-2048 Key Pair for Asymmetric B2B Token Signing:
     ```powershell
     # Generate RSA Private Key
     openssl genrsa -out .private/doku_snap_private.key 2048
     # Extract RSA Public Key
     openssl rsa -in .private/doku_snap_private.key -pubout -out .private/doku_snap_public.pem
     ```
   - Upload `doku_snap_public.pem` into DOKU Back Office under **Public Key Registration**.

---

## 2. ENVIRONMENT CONFIGURATION (`.env`)

Add the following environment variables to `C:\Users\CYBORG\BiConnect\.env` (or set in production environment store):

```ini
# =============================================================================
# ENVIRONMENT MODE
# =============================================================================
ENVIRONMENT=development
BICONNECT_ENVIRONMENT=development
DEBUG=true

# =============================================================================
# DOKU GATEWAY CORE SETTINGS
# =============================================================================
DOKU_MODE=sandbox
DOKU_SANDBOX_BASE_URL=https://api-sandbox.doku.com
DOKU_NOTIFICATION_URL=https://<your-public-tunnel-domain>/api/v1/payments/doku/notify

# =============================================================================
# DOKU CHECKOUT / QRIS CREDENTIALS
# =============================================================================
DOKU_CHECKOUT_ENABLED=true
DOKU_CHECKOUT_CLIENT_ID=YOUR_SANDBOX_CLIENT_ID
DOKU_CHECKOUT_SECRET_KEY=YOUR_SANDBOX_SECRET_KEY
DOKU_CHECKOUT_ACCESS_CONFIRMED=true

# =============================================================================
# DOKU SNAP VIRTUAL ACCOUNT CREDENTIALS (BRI & BJB)
# =============================================================================
DOKU_SNAP_ENABLED=true
DOKU_SNAP_CLIENT_ID=YOUR_SNAP_PARTNER_ID
DOKU_SNAP_CLIENT_SECRET=YOUR_SNAP_HMAC_SECRET
DOKU_SNAP_PRIVATE_KEY_PATH=.private/doku_snap_private.key
DOKU_SNAP_ACCESS_CONFIRMED=true
DOKU_BRI_VA_ENABLED=true
DOKU_BJB_VA_ENABLED=true

# =============================================================================
# OPTIONAL FEATURES
# =============================================================================
DOKU_PAYCHAT_ENABLED=false
DOKU_MOCK_ENABLED=true
```

---

## 3. PUBLIC TUNNEL & WEBHOOK ROUTING SETUP

DOKU Sandbox servers must be able to deliver signed HTTP POST callbacks to BiConnect.

### Option A: Cloudflare Tunnel (Recommended)
If Cloudflare Tunnel is already configured on the host:
```powershell
# Verify active tunnel status
cloudflared tunnel info
```
Target URL in DOKU Back Office:
- **Notification URL (Checkout):** `https://<tunnel-domain>/api/v1/payments/doku/notify`
- **Notification URL (SNAP VA):** `https://<tunnel-domain>/api/v1/payments/doku/snap-va/notify`

### Option B: ngrok Tunnel
```powershell
# Expose BiConnect Uvicorn server on port 8792
ngrok http 8792
```
Copy the assigned HTTPS forwarding URL (e.g. `https://abc-123.ngrok-free.app`) and configure it in the DOKU Dashboard:
- Set **Notification URL** to: `https://abc-123.ngrok-free.app/api/v1/payments/doku/notify`

---

## 4. PREFLIGHT CONNECTIVITY CHECK

Verify that your local backend processes and mounts the webhook routes:
```powershell
# Run the preflight test script
cmd.exe /c "set PYTHONPATH=backend;backend\tests && .\backend\.venv\Scripts\python.exe -m unittest backend/tests/test_doku_notification_webhook.py"
```
Expected output:
```text
Ran 6 tests in 0.152s
OK
```
