# 02. BiConnect System Architecture Specification

## 1. High-Level Architectural Diagram

```mermaid
flowchart TD
    subgraph ClientLayer ["Customer & Operator Layer"]
        WA["WhatsApp Client (Mobile / Web)"]
        ADMIN["Operator WhatsApp / Web Admin"]
    end

    subgraph GatewayLayer ["Ingress & Perimeter Security"]
        CF["Cloudflare Edge (HTTPS / TLS 1.3 / DDOS Protection)"]
        TUNNEL["Cloudflare Tunnel (cloudflared daemon)"]
        PROXY["Uvicorn Server (Port 8792 / 127.0.0.1)"]
    end

    subgraph FastAPILayer ["FastAPI Modular Application"]
        WH_WA["API.CO.ID Webhook (/webhooks/api-co-id/native)"]
        WH_DOKU["DOKU Webhook (/api/v1/payments/doku/notify)"]
        ADMIN_API["Admin & Health API (/api/admin, /health)"]
        ROUTER["CustomerSessionRouter (FSM Session Management)"]
        RECON["DokuReconciliationService (Check Status API)"]
        REMIND["ReminderService (Background Cron Task)"]
        FULFILL["VoucherFulfillmentService (Decoupled Engine)"]
    end

    subgraph DataLayer ["Persistence & Isolation Boundary"]
        SANDBOX_DB[(".private/sandbox_test_vault.sqlite")]
        PROD_DB[(".private/customer_vault.sqlite - PROTECTED")]
        OUTBOX["Notification Outbox & Renewal Queue"]
    end

    subgraph ExternalServices ["External Vendor Platforms"]
        DOKU_API["DOKU Checkout & Status API (Sandbox / Live)"]
        APICO_API["API.CO.ID Cloud Messaging API"]
        RUIJIE_CLOUD["Ruijie Networks Reyee Cloud Open API"]
    end

    WA -->|Inbound Events| CF --> TUNNEL --> PROXY --> WH_WA
    WH_WA -->|HMAC-SHA256 Validated| ROUTER
    ROUTER -->|Order Creation| FULFILL
    ROUTER -->|Interactive Responses| APICO_API --> WA

    DOKU_API -->|Payment Notifications| CF --> TUNNEL --> PROXY --> WH_DOKU
    WH_DOKU -->|HMAC Verified| FULFILL
    RECON -->|Active Query Status| DOKU_API
    RECON -->|Authoritative Fulfillment| FULFILL

    FULFILL -->|Atomic Commit| SANDBOX_DB
    FULFILL -->|Queue Notifications| OUTBOX
    OUTBOX -->|Outbound Dispatch| APICO_API
```

---

## 2. Core Architectural Principles

### 2.1 Decoupled Shared Fulfillment Engine
All payment authorization channels (DOKU Webhook Ingress, DOKU Check Status Reconciliation, and interactive WhatsApp buttons) delegate to a single shared service: `VoucherFulfillmentService`.
This eliminates duplication, enforces strict cross-validation against the canonical package catalog, handles renewal queues, and writes to the notification outbox.

### 2.2 Immutable Financial Snapshots
Order records snapshot the package code, quota, duration, max devices, price in IDR, and speed limit at the moment of order inception. Subsequent changes to catalog prices or definitions cannot retroactively mutate existing transactions.

### 2.3 Defense-in-Depth Cryptographic Signature Verification
1. **WhatsApp Native Ingress:** Every inbound JSON payload from API.CO.ID must carry an `X-Webhook-Signature` header matching HMAC-SHA256(`api_co_id_webhook_secret`, raw_body).
2. **DOKU Ingress:** Non-SNAP Checkout notifications must contain matching `Client-Id`, `Request-Id`, `Request-Timestamp`, and `Signature` calculated over target path and request digest.
3. **Constant-Time Verification:** All signature matches use `hmac.compare_digest` to eliminate timing attacks.

### 2.4 Strict Multi-Tenant & Database Segregation
- Automated testing and sandbox simulations are strictly bound to `.private/sandbox_test_vault.sqlite`.
- `.private/customer_vault.sqlite` is gated against any mutation from sandbox or mock runs.
- Customer session data is scoped strictly to the sanitized E.164 phone number.
