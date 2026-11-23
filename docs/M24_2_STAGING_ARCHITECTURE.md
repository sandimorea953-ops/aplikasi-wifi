# BICONNECT M24.2 — ISOLATED STAGING & SIMULATOR ARCHITECTURE

## 1. Executive Summary & Architecture Overview

Milestone **M24.2** establishes an isolated staging and testbed environment for the **BiConnect WhatsApp Commerce Engine & Local Simulator**. This architecture allows complete end-to-end customer interaction drills—including greeting, interactive 10-package catalog browsing, package selection, checkout snapshotting, mock QRIS payment simulation, and voucher fulfillment—without contacting any live external service or risking contamination of the production database.

```mermaid
flowchart TD
    subgraph StagingEnv["Isolated Staging & Local Acceptance Environment"]
        AdminBrowser["Playwright Headless Browser / Admin Operator\n(Desktop, Tablet, Mobile)"]
        PreviewServer["Node.js Static Preview Server\n(Port 4175 / scripts/preview.mjs)"]
        SimulatorUI["React Admin Dashboard\nWhatsApp Simulator Panel"]
        MockAPI["FastAPI / Admin Simulator Endpoints\n(/api/admin/simulator/*)"]
        Router["CustomerSessionRouter\n(Provider-Agnostic Engine)"]
        StagingDB[("Isolated Staging DB\n.private/staging_vault.sqlite\n(Keyring: staging-k1)")]
    end

    subgraph ProductionVPS["Production VPS 139.190.99.196 (M21.1 Deployed)"]
        ProdDB[("Production Vault DB\n/var/lib/biconnect/customer_vault.sqlite\n39 AVAILABLE, 1 QUARANTINED")]
        ProdBackend["biconnect-backend.service\nSTOP_SALE=true"]
        ProdWorker["biconnect-worker.service\nREPLENISHMENT_DISABLED"]
    end

    AdminBrowser -->|HTTP GET/POST :4175| PreviewServer
    PreviewServer --> SimulatorUI
    SimulatorUI --> MockAPI
    MockAPI --> Router
    Router --> StagingDB

    StagingDB -.->|FAIL-CLOSED GUARD\nZERO WRITES| ProdDB
```

---

## 2. Storage & Vault Isolation Boundary

| Attribute | Isolated Staging Environment | Production Environment (VPS 139.190.99.196) | Isolation Mechanism |
| :--- | :--- | :--- | :--- |
| **Database Path** | `.private/staging_vault.sqlite` | `/var/lib/biconnect/customer_vault.sqlite` | Absolute filesystem path separation |
| **Keyring / Key ID** | `staging-k1` (random 32-byte AES) | `prod-k1` (server-managed KMS key) | Keyring mismatch renders decryption impossible |
| **Table Schema** | 16 tables initialized via `CustomerDataStore` | 16 tables live with real inventory | Independent local schema bootstrap |
| **Inventory State** | Mock vouchers (`VC-MOCK-XXXXXX`) | 39 AVAILABLE, 1 QUARANTINED | Simulated orders use prefix `ORD-SIM-` |
| **Hard Guard** | `SecurityViolationError` on `customer_vault.sqlite` | Standard permission controls (mode 0600) | Software runtime fail-closed assertion |

### Fail-Closed Runtime Safety Guard
In `backend/app/services/whatsapp_simulator_service.py`, the simulator engine enforces:
```python
resolved_db = str(Path(target_store.db_path).resolve()).replace("\\", "/")
if "customer_vault.sqlite" in resolved_db and not ("test" in resolved_db.lower() or "simulator" in resolved_db.lower()):
    raise SecurityViolationError(
        f"SECURITY VIOLATION: WhatsAppSimulatorService cannot attach to production customer vault {resolved_db}."
    )
```
Any accidental configuration pointing to the production vault immediately halts execution before any database handle or connection is opened.

---

## 3. Network & Transport Isolation

1. **WhatsApp Transport:**
   - Provider mode: `API_CO_ID_MODE=MOCK`.
   - Meta Cloud API mode: `META_WA_MODE=MOCK`.
   - Inbound message ingress: Handled strictly via in-memory or simulated webhook dispatch. Zero HTTP calls egress to `https://api.co.id` or `https://graph.facebook.com`.
2. **Ruijie Cloud Transport:**
   - Mode: `RUIJIE_MODE=mock`.
   - Automatic Replenishment: `REPLENISHMENT_ENABLED=false`.
   - Commercial Voucher Writes: `DISABLED`. Zero writes dispatched to Ruijie Cloud Open API.
3. **Payment Transport:**
   - DOKU Checkout mode: `MOCK_QRIS`.
   - DOKU LIVE: `DISABLED`.
   - Payment settlements: Simulated locally via `/api/admin/simulator/simulate-payment`.

---

## 4. Port Allocations & Execution Pipeline

- **Frontend Preview Server:** Native Node.js HTTP server running on port `4175` (`admin-dashboard/scripts/preview.mjs`). Bypasses esbuild child process invocation to prevent Windows sandbox permission anomalies.
- **Admin API Ingress:** Served via standard FastAPI routes or Playwright mocked API route handlers (`page.route('**/api/admin/**', ...)`).
- **Session Locking:** Per-customer thread lock (`threading.Lock`) allocated by normalized E.164 phone number (`628...`). Eliminates race conditions during rapid consecutive interactive clicks.
