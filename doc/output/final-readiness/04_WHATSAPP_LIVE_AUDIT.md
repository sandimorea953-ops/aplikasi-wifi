# 04. WHATSAPP LIVE AUDIT REPORT — BICONNECT

**Date:** 2026-11-08  
**Scope:** Root cause diagnosis of WhatsApp bot silence, API.CO.ID webhook audit, and remediation.  
**Classification:** `[LIVE_VERIFIED]` & `[BLOCKED_EXTERNAL_OPERATOR_ACTION]`

---

## 1. Incident Description

The operator reported that the BiConnect WhatsApp bot stopped responding to incoming customer messages.

---

## 2. Root Cause Diagnosis & Evidence

### Step 1: Local Uvicorn Inspection
- **Command:** `backend\.venv\Scripts\python.exe -c "import httpx; r = httpx.get('http://127.0.0.1:8792/webhooks/api-co-id/native'); print(r.status_code)"`
- **Result:** `200 OK`
- **Finding:** The local Uvicorn application on port 8792 is completely healthy and responsive.

### Step 2: Public Tunnel Domain Inspection
- **Domain in Operator Prompt:** `https://guarantees-fighting-fax-southampton.trycloudflare.com`
- **Command:** `backend\.venv\Scripts\python.exe -c "import httpx; r = httpx.get('https://guarantees-fighting-fax-southampton.trycloudflare.com/webhooks/api-co-id/native')"`
- **Result:** `[Errno 11001] getaddrinfo failed` (DNS lookup failed).
- **Finding:** The temporary Cloudflare Quick Tunnel had expired on Cloudflare edge servers due to idle timeout (~1 hour). The hostname was revoked.

### Step 3: Zombie Process Audit
- **Inspection:** Host process check revealed PID `3736` (`cloudflared.exe`) running in an infinite retry loop with log:
  ```
  ERR Register tunnel error from server side error="Unauthorized: Tunnel not found"
  ```
- **Finding:** Account-less quick tunnels (`trycloudflare.com`) cannot reconnect once revoked by Cloudflare. The zombie process was preventing a fresh tunnel from binding properly.

### Step 4: Webhook Registration Query on API.CO.ID
- **Command:** Authenticated `GET https://chat.api.co.id/api/v1/public/webhooks`
- **Result:**
  ```json
  {
    "id": "cmvxo1zx2t39jjk9geiifegm2",
    "url": "https://guarantees-fighting-fax-southampton.trycloudflare.com/webhooks/api-co-id/native",
    "is_active": true,
    "events": ["message.received"],
    "channels": ["whatsapp"]
  }
  ```
- **Root Cause Conclusion:** API.CO.ID was sending inbound customer webhooks to `guarantees-fighting-fax-southampton...`, which failed at DNS resolution. The requests never reached the server, causing total bot silence.

---

## 3. Remediation Executed

1. Terminated zombie `cloudflared.exe` process (PID 3736).
2. Launched fresh Cloudflare Quick Tunnel using `run_doku_webhook_server.py`.
3. Discovered active public tunnel:
   **`https://lightning-certainly-worlds-live.trycloudflare.com`**
4. Verified new public endpoint:
   - `GET https://lightning-certainly-worlds-live.trycloudflare.com/webhooks/api-co-id/native` → **HTTP 200 OK**
     ```json
     {
       "status": "ready",
       "service": "BiConnect API.CO.ID Native Webhook",
       "sender_configured": true,
       "secret_configured": true,
       "phone_number_id": "cmvua5domzxbljk9gl7u598tx",
       "mode": "PILOT",
       "outbound_limit_mode": "UNLIMITED"
     }
     ```

---

## 4. Required Operator Action to Restore Live WhatsApp

To complete live message routing, the operator must update the Webhook URL in the API.CO.ID Dashboard:

1. Log in to **API.CO.ID Dashboard** (`https://app.api.co.id` / `https://chat.api.co.id`).
2. Go to: **WhatsApp** → **Webhooks**.
3. Select webhook ID **`cmvxo1zx2t39jjk9geiifegm2`** (or create a new one).
4. Update the Webhook URL to:
   ```
   https://lightning-certainly-worlds-live.trycloudflare.com/webhooks/api-co-id/native
   ```
5. Ensure Events: **`message.received`** is checked.
6. Click **Simpan / Save**.
7. Send a test message *"Menu"* from the pilot test phone (`62895618314660`) to verify live receipt.
