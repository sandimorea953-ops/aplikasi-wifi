# BiConnect — Production Readiness Matrix

This matrix evaluates every functional and non-functional requirement across BiConnect to determine production readiness.

## Status Legend
- `LIVE_VERIFIED`: Verified in live production with actual external services.
- `READ_ONLY_VERIFIED`: Verified with live read-only external API calls.
- `SANDBOX_VERIFIED`: Verified in provider sandbox environment (e.g. DOKU sandbox).
- `MOCK_VERIFIED`: Verified against local mock engine / contract fixtures with automated tests.
- `DEPLOYED_MOCK`: Safely deployed to VPS production in mock/safe mode.
- `BLOCKED_EXTERNAL`: Blocked by external third-party restriction.
- `NOT_STARTED` / `IN_PROGRESS`: Self-explanatory.

---

## 1. Functional Capabilities Matrix

| Domain | Feature | Implementation File | Verification Status | Notes |
|---|---|---|---|---|
| **WhatsApp Customer** | 1. Beli Voucher WiFi | `customer_router.py`, `native_information.py` | `MOCK_VERIFIED` | Canonical 8 packages, native interactive lists. |
| **WhatsApp Customer** | 2. Cek Kuota & Masa Aktif | `customer_router.py`, `voucher_operations.py` | `MOCK_VERIFIED` | Normalizes consumed, remaining, expiry. |
| **WhatsApp Customer** | 3. Kelola Perangkat | `kelola_perangkat.py` | `MOCK_VERIFIED` | Device lookup, masked MAC, unbind workflow. |
| **WhatsApp Customer** | 4. Riwayat Pembelian | `customer_router.py`, `customer_store.py` | `MOCK_VERIFIED` | Past orders, encrypted storage, voucher recovery. |
| **WhatsApp Customer** | 5. Beli Ulang | `repurchase_flow.py` | `MOCK_VERIFIED` | Quick repurchase of active or expired package. |
| **WhatsApp Customer** | 6. Bantuan Admin | `native_information.py` | `MOCK_VERIFIED` | Admin contact instructions & escalation. |
| **WhatsApp Customer** | 7. Informasi Jaringan | `native_information.py` | `MOCK_VERIFIED` | Network status, coverage info. |
| **WhatsApp Customer** | 8. FAQ | `native_information.py` | `MOCK_VERIFIED` | Service guide, payment FAQ, unbind guide. |
| **WhatsApp Ingress** | Inbound Webhook & HMAC | `api_co_id_webhook.py`, `api_co_id_durable_pilot.py` | `MOCK_VERIFIED` | Constant-time HMAC-SHA256, WAMID dedup. |
| **WhatsApp Egress** | Outbound Dispatch | `api_co_id_durable_pilot.py` | `BLOCKED_EXTERNAL` | Blocked by Meta Error 131031. Acceptance tracked. |
| **WhatsApp Ingress** | Delivery Reconciliation | `api_co_id_durable_pilot.py` | `MOCK_VERIFIED` | Reconciles `ACCEPTED` -> `DELIVERED`/`READ`. |
| **Ruijie Integration** | Voucher Inventory Model | `voucher_inventory.py`, `voucher_crypto.py` | `MOCK_VERIFIED` | Fernet encrypted credentials, 6-char `[a-z0-9]`. |
| **Ruijie Integration** | Real Inventory Vault (Path A) | `voucher_inventory.py`, `customer_store.py` | `DEPLOYED_MOCK` | All 8 packages mapped, atomic CAS reservation, zero credential leakage. |
| **Ruijie Integration** | Idempotent Issuance | `voucher_fulfillment.py` | `MOCK_VERIFIED` | Idempotent per order, prevents double issuance. |
| **Ruijie Integration** | Smart FUP & Throttling | `ruijie_readiness.py`, `customer_router.py` | `MOCK_VERIFIED` | Normalized status: NORMAL..QUOTA_EXHAUSTED. |
| **Payment Gateway** | DOKU Sandbox QRIS | `checkout.py`, `checkout_adapter.py` | `SANDBOX_VERIFIED` | Preflight HTTP 200, authentic QRIS generation. |
| **Payment Gateway** | Signature Validation | `snap_auth.py`, `doku_webhook.py` | `SANDBOX_VERIFIED` | Raw body HMAC-SHA256, replay protection. |
| **Payment Gateway** | Payment Reconciliation | `doku_reconciliation.py` | `MOCK_VERIFIED` | Reconciles paid orders, prevents duplicates. |
| **Admin Dashboard** | Main KPIs & Charts | `admin-dashboard/src/App.tsx` | `MOCK_VERIFIED` | Revenue, Orders, Vouchers, Health monitoring. |
| **Admin Dashboard** | Orders & Payments | `admin-dashboard/src/lib/api.ts` | `MOCK_VERIFIED` | Search, filter, reconciliation actions. |
| **Admin Dashboard** | Vouchers & Customers | `admin-dashboard/src/lib/api.ts` | `MOCK_VERIFIED` | Masked voucher credentials, customer history. |
| **Admin Dashboard** | Emergency Controls | `admin-dashboard/src/components/` | `MOCK_VERIFIED` | STOP_SALE, emergency stop, health probes. |

---

## 2. Infrastructure & Operations Matrix

| Area | Component | Verification Status | Evidence / Notes |
|---|---|---|---|
| **Host** | Ubuntu 24.04 VPS (139.190.99.196) | `DEPLOYED_MOCK` | Verified active and accessible via SSH. |
| **Process Manager** | Systemd daemons | `DEPLOYED_MOCK` | `biconnect-backend` & `biconnect-worker` active. |
| **Web Server** | Nginx reverse proxy | `DEPLOYED_MOCK` | Port 8794 -> 8792 (API), Port 8793 (Admin). |
| **Tunnel** | Cloudflare Tunnel daemon | `DEPLOYED_MOCK` | `cloudflared.service` active on VPS. |
| **Database** | SQLite WAL mode | `DEPLOYED_MOCK` | Integrity OK, persistent in `/var/lib/biconnect/`. |
| **Backup** | Automated SQLite backup | `DEPLOYED_MOCK` | `backup_sqlite.sh` & `verify_restore_sqlite.sh`. |
| **Rollback** | Atomic symlink rollback | `DEPLOYED_MOCK` | `rollback.sh` verified with 232 test cases. |
| **Release Artifact** | M16.2 Bundle (166 files) | `DEPLOYED_MOCK` | SHA-256: `1c1fc9ee06981b96741ab79f6a31fec57528462760b362cd5064037e090019c6`. Active on VPS. |
| **Rollback Target** | M15.5 Bundle (165 files) | `DEPLOYED_MOCK` | Verified rollback target linked to `/opt/biconnect/previous`. |

---

## 3. Overall Production Readiness Verdict

**Current Engineering Verdict:** `BICONNECT_ENGINEERING_ACCEPTED`  
**Deployment Verdict:** `M16_2_PRODUCTION_MOCK_DEPLOYED — REAL_INVENTORY_PILOT_PENDING`  
**Prerequisites for Live Public Launch:**
1. Meta WABA Account restored (Error 131031 resolved via Meta Business Support appeal).
2. Ruijie Open API application scope approved for Group ID `8141116` (Ticket CS261024-0020). Zero customer impact: Path A (real pre-provisioned vault inventory) is fully ready.
3. Live payment gateway merchant KYB approval & live QRIS settlement credentials installed.
4. API.CO.ID master key rotated via dashboard and installed via `install_api_co_id_key.ps1`.
