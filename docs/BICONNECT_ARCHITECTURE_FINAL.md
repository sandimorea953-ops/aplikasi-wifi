# BICONNECT — FINAL SYSTEM ARCHITECTURE

**Document ID**: `BICONNECT-ARCH-FINAL-01`  
**Date**: 4 November 2026  
**Architect**: BiConnect Principal Software Architect  
**Status**: APPROVED & ACTIVE IN CODE  

---

## 1. ARCHITECTURAL OVERVIEW

BiConnect is designed as a modular, resilient, and observable event-driven architecture centered on the customer journey over WhatsApp.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       WHATSAPP BUSINESS CLIENT                              │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ HTTPS Webhooks (Inbound / Outbound)
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                  API.CO.ID PROVIDER INFRASTRUCTURE                          │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ HTTPS Native Callback / Signature
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                      BICONNECT INGRESS & DISPATCH                           │
│  • Endpoint: /webhooks/api-co-id/native                                     │
│  • Security: HMAC-SHA256 signature, WAMID deduplication, Replay guard       │
│  • Throttling: Sliding-window customer & global rate limiters               │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ Processed Customer Events
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                  CUSTOMER CONVERSATION ENGINE (FSM)                         │
│  • Class: CustomerSessionRouter                                             │
│  • States: MENU, CATALOG, DETAIL, PURCHASE, PAYMENT, QUOTA, DEVICES, UNBIND │
│  • Invariants: OrderSnapshot -> validate_order_voucher_match()              │
└──────────────┬───────────────────────┬──────────────────────────────┬───────┘
               │                       │                              │
               ▼                       ▼                              ▼
┌─────────────────────────┐ ┌─────────────────────────┐ ┌────────────────────┐
│    PAYMENT GATEWAY      │ │   NETWORK INTEGRATION   │ │  REMINDER WORKER   │
│ • DOKU Checkout / SNAP  │ │ • Ruijie Cloud OpenAPI  │ │ • 10% Low Quota    │
│ • Sandbox Verified      │ │ • Reyee EG310GH-P-E AP  │ │ • H-1 Expiration   │
│ • Strict Amount Match   │ │ • Read-Only Gate Active │ │ • 60s Polling Loop │
└─────────────────────────┘ └─────────────────────────┘ └────────────────────┘
               │                       │                              │
               └───────────────────────┼──────────────────────────────┘
                                       │ Atomic Operations
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                       DURABLE PERSISTENCE LAYER                             │
│  • SQLite Vault: .private/customer_vault.sqlite                             │
│  • Tables: customer_orders, customer_vouchers, device_unbind_requests,      │
│            voucher_attempt_logs, voucher_concurrency_locks,                 │
│            notification_preferences, reminders_sent_ledger                  │
│  • Multi-Worker Safety: DB Concurrency Locks with TTL, Durable Rate Limiter │
│  • PostgreSQL Support: Mirror DDL & Migration Utility Tested                │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. COMPONENT DEEP DIVE

### 2.1. Customer Router FSM (`CustomerSessionRouter`)
Located in [`backend/app/services/customer_router.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/services/customer_router.py).
- Manages conversational transitions across 8 canonical menus.
- Protects staged orders from race conditions using `OrderSnapshot`.
- Handles interactive list message payloads (`list_reply`) and reply button selections (`button_reply`).
- Automatically times out inactive sessions after 900 seconds (15 minutes).

### 2.2. Domain Models & Invariant Protections
Located in [`backend/app/domain/order_snapshot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/order_snapshot.py) and [`packages.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/packages.py).
- **`OrderSnapshot`**: Immutable snapshot capturing package code, quota, duration, price, max devices, and speed.
- **`VoucherSnapshot`**: Allocation record created solely upon validated payment.
- **`validate_order_voucher_match(order, voucher)`**: Cross-validates all 5 dimensions before voucher issuance.

### 2.3. Ruijie Cloud Open API Integration
Located in [`backend/app/integrations/ruijie_open_api/`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/).
- Interacts with Ruijie Cloud API Gateway (`cloud-as.ruijienetworks.com`).
- Enforces strict read-only policy for monitoring gateway status, vouchers, and connected devices.
- Gateway model: Reyee EG310GH-P-E.
- Group ID: `8141116`.

### 2.4. Durable Rate Limiter & Concurrency Lock
Located in [`backend/app/domain/customer_store.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/customer_store.py).
- **`voucher_attempt_logs`**: Durable sliding window (5 failed attempts per 15 minutes) persisted in SQLite, surviving server restarts and multiple Uvicorn worker processes.
- **`voucher_concurrency_locks`**: Optimistic database lock with 30-second TTL to prevent concurrent modifications across workers.
