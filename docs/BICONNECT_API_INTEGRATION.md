# BiConnect — API Integration Reference (v1.0.0-RC1)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Target:** API Engineering & Integration Teams  
**Date:** 2026-11-02  

---

## 1. WhatsApp Business API Integration (API.CO.ID)

BiConnect integrates with API.CO.ID for native WhatsApp Business messaging, utilizing webhook reception for inbound interactions and REST dispatch for outbound responses.

### 1.1 Webhook Reception Specifications
- **HTTP Method:** `POST`
- **Path:** `/webhook/api-co-id/native`
- **Security Header:** `X-Hub-Signature-256` (HMAC-SHA256 of the raw body using the configured shared secret).
- **Fail-Closed Gate:** Requests without valid signatures are rejected immediately with HTTP 403 Forbidden without database query or memory allocation.

```
+-------------------------------------------------------------+
| Inbound Payload Schema (API.CO.ID Standard)                 |
+-------------------------------------------------------------+
{
  "event": "message.received",
  "data": {
    "id": "cmvzev...",
    "from": "628***4660",
    "timestamp": 1730536240,
    "type": "text",
    "body": "Halo",
    "context": {
      "id": "wamid.HBg..."
    }
  }
}
```

### 1.2 Outbound Dispatch Format
All outbound requests are dispatched to API.CO.ID via HTTPS POST with bearer token authentication (`Authorization: Bearer <API_TOKEN>`).

#### A. Standard Text Message
```json
{
  "device_id": "c8300898-75eb-4e6f-991f-f1bbd0676678",
  "recipient": "628***4660",
  "type": "text",
  "message": "Halo! Selamat datang di BiConnect Hotspot...\nKetik angka untuk memilih:\n1. Beli Paket Baru\n2. Cek Kuota..."
}
```

#### B. Interactive List Message (Native)
```json
{
  "device_id": "c8300898-75eb-4e6f-991f-f1bbd0676678",
  "recipient": "628***4660",
  "type": "list",
  "header": "Pilihan Layanan BiConnect",
  "body": "Silakan pilih salah satu layanan di bawah ini:",
  "footer": "BiConnect Wi-Fi Automation",
  "button_text": "Lihat Menu",
  "sections": [
    {
      "title": "Layanan Utama",
      "rows": [
        {"id": "menu_1", "title": "1. Beli Paket", "description": "Pilih dari 8 paket hemat"},
        {"id": "menu_2", "title": "2. Cek Kuota", "description": "Lihat sisa kuota aktif"}
      ]
    }
  ]
}
```

*Note: If the vendor device or client does not support interactive list rendering, BiConnect automatically falls back to clean, standardized numbered text.*

---

## 2. Ruijie Cloud Open API Integration

BiConnect communicates with Ruijie Cloud Open API for voucher generation, bandwidth throttling, and active session monitoring.

### 2.1 Authentication & Token Lifecycle
1. Request an access token via `POST https://cloud-as.ruijienetworks.com/api/v1/auth/token`:
   ```json
   {
     "appId": "RUIJIE_APP_ID",
     "appSecret": "RUIJIE_APP_SECRET"
   }
   ```
2. Response contains JWT access token with an expiration of 7200 seconds. BiConnect caches the token and automatically refreshes it 300 seconds prior to expiration.

### 2.2 Safety Guard: `RuijieLiveDisabled`
To protect customer production networks during development and testing:
- `RUIJIE_MODE=mock` is hardcoded as default.
- Any attempt to invoke provisioning endpoints against real hardware raises `RuijieLiveDisabled`.
- Transition to live mode strictly requires:
  1. Signed network authorization document.
  2. Production App ID, App Secret, Tenant ID, and Network Group ID.
  3. Setting `RUIJIE_MODE=live` in verified production environment.

---

## 3. Payment Gateway Integration

### 3.1 DOKU QRIS Sandbox / Simulator
- **Generation:** Generates EMVCo-compliant QRIS payloads or simulation payment strings for order checkout.
- **Webhook Callback:**
  - Path: `/doku/notification`
  - Validates `Request-Id`, `Request-Timestamp`, and `Signature`.
  - Signature is computed as `HMAC-SHA256(ClientID + RequestId + Timestamp + Path + Digest, SharedKey)`.
  - Idempotent order status update (`PAID`) triggers voucher provisioning.

### 3.2 Midtrans Gateway (Safe Non-Prod Isolation)
- Midtrans Snap integration code exists within `backend/app/integrations/midtrans.py`.
- In all non-production and development environments, `MIDTRANS_ENABLED` is strictly set to `false`.
- Calling payment creation while disabled yields a safe descriptive response (`MIDTRANS_GATEWAY_DISABLED_IN_SANDBOX`) without attempting external network calls.

