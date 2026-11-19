# BICONNECT — API REFERENCE & INTEGRATION CONTRACTS
## Master REST & Webhook Specification

---

## 1. System Endpoints

### 1.1 Liveness Probe
- **Method:** `GET`
- **Path:** `/health`
- **Purpose:** Fast container/process liveness check. Does not touch database or external networks.
- **Response `200 OK`:**
```json
{
  "status": "ok"
}
```

### 1.2 Readiness Probe
- **Method:** `GET`
- **Path:** `/ready`
- **Purpose:** Evaluates SQLite database connectivity, production configuration completeness, and DRY_RUN mode.
- **Response `200 OK`:**
```json
{
  "status": "ready",
  "checks": {
    "vault_sqlite": "ok",
    "production_config": "ok",
    "ai_controller_mode": "DRY_RUN"
  }
}
```

---

## 2. Customer & Catalog Endpoints

### 2.1 List Packages
- **Method:** `GET`
- **Path:** `/packages`
- **Purpose:** Returns the canonical 8-package voucher catalog.
- **Response `200 OK`:**
```json
[
  {
    "code": "8JAM_2GB",
    "name": "2 GB / 8 Jam",
    "quota_mb": 2048,
    "quota_bytes": 2147483648,
    "duration_minutes": 480,
    "duration_seconds": 28800,
    "price_idr": 6000,
    "max_devices": 1,
    "speed_mbps": 5,
    "category": "HARIAN"
  },
  {
    "code": "1HARI_5GB",
    "name": "5 GB / 1 Hari",
    "quota_mb": 5120,
    "quota_bytes": 5368709120,
    "duration_minutes": 1440,
    "duration_seconds": 86400,
    "price_idr": 11000,
    "max_devices": 1,
    "speed_mbps": 5,
    "category": "HARIAN"
  },
  {
    "code": "3HARI_12GB",
    "name": "12 GB / 3 Hari",
    "quota_mb": 12288,
    "quota_bytes": 12884901888,
    "duration_minutes": 43200,
    "duration_seconds": 259200,
    "price_idr": 22000,
    "max_devices": 1,
    "speed_mbps": 5,
    "category": "MINGGUAN"
  },
  {
    "code": "7HARI_25GB",
    "name": "25 GB / 7 Hari",
    "quota_mb": 25600,
    "quota_bytes": 26843545600,
    "duration_minutes": 10080,
    "duration_seconds": 604800,
    "price_idr": 40000,
    "max_devices": 1,
    "speed_mbps": 5,
    "category": "MINGGUAN"
  },
  {
    "code": "14HARI_50GB",
    "name": "50 GB / 14 Hari",
    "quota_mb": 51200,
    "quota_bytes": 53687091200,
    "duration_minutes": 20160,
    "duration_seconds": 1209600,
    "price_idr": 65000,
    "max_devices": 1,
    "speed_mbps": 5,
    "category": "BULANAN"
  },
  {
    "code": "30HARI_80GB",
    "name": "80 GB / 30 Hari",
    "quota_mb": 81920,
    "quota_bytes": 85899345920,
    "duration_minutes": 43200,
    "duration_seconds": 2592000,
    "price_idr": 100000,
    "max_devices": 1,
    "speed_mbps": 5,
    "category": "BULANAN"
  },
  {
    "code": "30HARI_140GB_2HP",
    "name": "140 GB / 30 Hari (2 HP)",
    "quota_mb": 143360,
    "quota_bytes": 150323855360,
    "duration_minutes": 43200,
    "duration_seconds": 2592000,
    "price_idr": 150000,
    "max_devices": 2,
    "speed_mbps": 5,
    "category": "BULANAN"
  },
  {
    "code": "30HARI_190GB_3HP",
    "name": "190 GB / 30 Hari (3 HP)",
    "quota_mb": 194560,
    "quota_bytes": 204010946560,
    "duration_minutes": 43200,
    "duration_seconds": 2592000,
    "price_idr": 200000,
    "max_devices": 3,
    "speed_mbps": 5,
    "category": "BULANAN"
  }
]
```

### 2.2 Create Order
- **Method:** `POST`
- **Path:** `/orders`
- **Request Body:**
```json
{
  "customer_phone": "62895618314660",
  "package_code": "1HARI_2GB"
}
```
- **Response `201 Created`:**
```json
{
  "order_id": "ORD-20261115-A1B2C3",
  "status": "PENDING",
  "package_code": "1HARI_2GB",
  "amount_idr": 6000,
  "qris_url": "https://api-sandbox.doku.com/checkout/v1/payment/...",
  "expires_at": "2026-11-15T12:00:00Z"
}
```

---

## 3. Webhook Contracts

### 3.1 API.CO.ID Native WhatsApp Webhook
- **Method:** `POST`
- **Path:** `/webhooks/api-co-id/native`
- **Security:** HMAC-SHA256 signature verification in `X-Hub-Signature-256` or provider auth header.
- **Request Payload Structure:**
```json
{
  "object": "whatsapp_business_account",
  "entry": [
    {
      "id": "938285798175147",
      "changes": [
        {
          "field": "messages",
          "value": {
            "messaging_product": "whatsapp",
            "metadata": {
              "display_phone_number": "+6285121114667",
              "phone_number_id": "cmvua5domzxbljk9gl7u598tx"
            },
            "contacts": [
              {
                "profile": { "name": "Budi" },
                "wa_id": "62895618314660"
              }
            ],
            "messages": [
              {
                "from": "62895618314660",
                "id": "wamid.HBgMNjI4OTU2MTgzMTQ2NhUCABEYEkMyQkRDOTUzN0M0NUI2NDk5QwA=",
                "timestamp": "1731671000",
                "text": { "body": "Beli Voucher" },
                "type": "text"
              }
            ]
          }
        }
      ]
    }
  ]
}
```
- **Response `200 OK`:**
```json
{
  "status": "received",
  "message_id": "wamid.HBgMNjI4OTU2MTgzMTQ2NhUCABEYEkMyQkRDOTUzN0M0NUI2NDk5QwA="
}
```

### 3.2 DOKU Payment Webhook
- **Method:** `POST`
- **Path:** `/payments/doku/notifications`
- **Security:** HMAC-SHA256 signature verification over Request-ID + Request-Timestamp + Request-Target + Digest.
- **Headers Required:**
  - `Client-Id: BRN-0263-1794073426178`
  - `Request-Id: REQ-...`
  - `Request-Timestamp: 2026-11-15T12:00:00Z`
  - `Signature: HMACSHA256=...`
- **Request Body:**
```json
{
  "order": {
    "invoice_number": "INV-ORD-20261115-A1B2C3",
    "amount": 6000
  },
  "transaction": {
    "status": "SUCCESS",
    "date": "2026-11-15T12:00:05Z",
    "type": "QRIS"
  }
}
```
- **Response `200 OK`:**
```json
{
  "status": "PROCESSED",
  "invoice_number": "INV-ORD-20261115-A1B2C3"
}
```

---

## 4. Admin Management Endpoints

### 4.1 Unbind Tickets
- `GET /admin/unbind-tickets`: List open device unbinding tickets.
- `GET /admin/unbind-tickets/{ticket_id}`: Detail unbind ticket.
- `POST /admin/unbind-tickets/{ticket_id}/start`: Claim ticket by operator.
- `POST /admin/unbind-tickets/{ticket_id}/verify-and-complete`: Execute unbind via Ruijie Cloud API.

### 4.2 Customer Vault Summary
- `GET /admin/customer-vault-summary`: Aggregated order, voucher, revenue, and active device statistics.

### 4.3 Outbox Status & Re-queue
- `GET /admin/outbox/status`: Real-time queue metrics (PENDING, PROCESSING, SENT, FAILED, DEAD_LETTER).
- `POST /admin/outbox/retry`: Retry failed outbox messages.
