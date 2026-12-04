# 16. Known Technical Limitations & Vendor Boundaries

## 1. Ruijie Reyee Cloud Open API Write Boundary
- **Limitation:** Ruijie Networks Reyee Cloud Open API (`https://cloud-as.ruijienetworks.com`) does not expose a public programmatic voucher creation endpoint (`/service/api/open/auth/voucher/add`) on standard cloud tiers.
- **Impact:** Real-time on-demand creation of vouchers directly via Ruijie Cloud HTTP API is unavailable without specialized on-premise hardware RADIUS integration.
- **Architectural Mitigation:** Pre-provisioned voucher inventory (`voucher_inventory_mock` / `voucher_purchase.py`). Hotspot voucher batches generated in the Ruijie Cloud web portal are imported into BiConnect and allocated instantaneously upon verified payment.

---

## 2. Ephemeral Quick Tunnels
- **Limitation:** Cloudflare Quick Tunnels (`*.trycloudflare.com`) are transient. When the `cloudflared` process restarts, a new URL is assigned.
- **Impact:** Webhook URLs in DOKU and API.CO.ID must be manually updated whenever a Quick Tunnel restarts.
- **Production Solution:** Implement the Cloudflare Named Tunnel on `api.biconnect.id` as detailed in `12_DEPLOYMENT_GUIDE.md`.

---

## 3. SQLite Concurrency Thresholds
- **Limitation:** SQLite uses file-level locking for writes.
- **Impact:** At volumes exceeding 50 concurrent transactions per second, database contention (busy lock timeouts) may occur.
- **Current Mitigation:** WAL (Write-Ahead Logging) mode and connection timeouts.
- **Future Scale Path:** Seamless migration to PostgreSQL using SQLAlchemy models defined in `backend/app/db/models.py`.

---

## 4. WhatsApp Pilot Allowlist Enforcement
- **Limitation:** In `PILOT` mode, API.CO.ID enforces an allowlist (`API_CO_ID_TEST_RECIPIENT`).
- **Impact:** Customers outside the allowlist receive automated deflection notices during pilot runs.
- **Production Solution:** Toggle `API_CO_ID_MODE=PRODUCTION` after completing operator acceptance.
