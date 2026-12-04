# BICONNECT M34 EXTENSION — AUTOMATIC POST-PAIRING BAILEYS CATALOG ACTIVATION & OPERATOR GUIDE

**Date:** 2026-12-02  
**Milestone:** M34 Extension  
**Target Bot Number:** `6285121114667`  
**Allowlisted Customer Handset:** `6285899221961`

---

## 1. Separated Final Status Report

| Status Key | Current Value | Direct Basis |
|---|---|---|
| **`BAILEYS_CONNECTED`** | **`FALSE` (`DISCONNECTED` / NOT PAIRED YET)** | No live WhatsApp QR pairing or messaging was executed during implementation |
| **`CATALOG_AUTO_INITIALIZED`** | **`READY_ON_PAIRING` (Auto-triggers upon `open` on `6285121114667`)** | Verified via loopback signed webhook + lifecycle manager (`test_01`–`test_04`) |
| **`CATALOG_10_PACKAGES_READY`** | **`TRUE` (`MOCK_VERIFIED` — 10/10 SKUs loaded from `CANONICAL_CATALOG_REGISTRY`)** | `BOT_8JAM_2GB`..`BOT_3AKUN_200GB` (`BOT_30HARI_150GB_1HP = Rp135.000`), M33 descriptions & PNGs verified |
| **`LIVE_MESSAGING_BLOCKED_OR_AUTHORIZED`** | **`BLOCKED`** | `baileys_live_outbound_authorized=False`, `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `.private/api-co-id-pilot.stop` active |

---

## 2. Implemented Architecture Across Backend & Node Bridge

### Backend ([baileys_catalog_lifecycle.py](file:///c:/Users/CYBORG/BiConnect/backend/app/services/baileys_catalog_lifecycle.py), [whatsapp_health.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/whatsapp_health.py), [direct_adapter_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/direct_adapter_webhook.py), [config.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/config.py), [main.py](file:///c:/Users/CYBORG/BiConnect/backend/app/main.py))
- **Pre-Activation Verification (Phase 10):** Triggered on Baileys `connection.update` (`open`). Verifies exact account digits `6285121114667`, session validity, SQLite/backend health, operator enablement (`BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true`), safety posture, duplicate-init locking, and all 10 SKUs. Wrong account numbers (`!= 6285121114667`) immediately mark `REJECTED_WRONG_NUMBER` and refuse bot activation.
- **Automatic Catalog Loading (Phase 11):** Loads 10 active SKUs from `CANONICAL_CATALOG_REGISTRY`, verifies SKU uniqueness, pricing (`BOT_30HARI_150GB_1HP = Rp135000`), quota/validity/devices, M33 descriptions, and existing M33 PNGs (`integrations/meta_catalog/images/BOT_*.png`), registers commands (`Halo`, `Menu`, `Paket`, `Katalog`, `Beli`, `Cek Pesanan`, `Cek Voucher`, `Bantuan`), and stores a deterministic SHA-256 `catalog_registry_checksum`. Zero Meta Commerce Manager calls.
- **Conversational Catalog (Phase 12):** Reliable numbered text menus for Baileys (`1. Lihat Paket WiFi`..`5. Bantuan`, `Katalog` displaying all 10 packages with prices), server-side authoritative pricing (ignores client-supplied price tampering), `STOP_SALE` enforcement, and explicit sandbox-only test checkout.
- **Restart Recovery (Phase 13):** `recover_on_restart()` restores paired session, authenticated bot number, conversation state (`m33_1_sessions`), pending notifications (`m33_1_notifications`), inbound deduplication (`m33_1_inbound_dedup`), and historical send budget (`m34_outbound_budget`) without requiring QR re-pairing or resetting counters.
- **Read-Only Health Endpoints (Phase 14):** `GET /health/whatsapp` and `GET /health/whatsapp/catalog` return safe readiness metrics (`provider: "baileys"`, `connection_status`, `authenticated_bot_number`, `catalog_initialized`, `catalog_package_count`, `catalog_registry_checksum`, `last_successful_initialization`, `inbound_processing_enabled`, `outbound_messaging_enabled`, `stop_sale_enabled`, separated Phase 15 states) with zero secret/credential leakage.

### Node Direct Adapter ([config.ts](file:///c:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/config.ts), [baileys_transport.ts](file:///c:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/transport/baileys_transport.ts), [server.ts](file:///c:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/server.ts))
- Opt-in non-production `BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true` unlocks QR pairing for `6285121114667` while keeping default `false` fail-closed M30.4/M32.1 guards intact and blocking `production` env unconditionally.
- `handleConnectionUpdate` emits signed loopback `POST /webhooks/direct-adapter/connection-update` upon verified `open` on `6285121114667` and immediately shuts down if an unexpected account connects.

---

## 3. Verified Post-Edit Test Summary

- **Full Backend Regression (`python backend/scripts/run_all_backend_tests.py`):** **133 modules**, **1641 discovered**, **1418 executed**, **1418 PASS**, **0 failed**, **0 errors**, **223 skipped** (Architectural PostgreSQL companion skips) in **425.06s**.
- **Node Direct Adapter Suite (`node --experimental-strip-types --test tests/*.test.ts`):** **39 / 39 PASS**, **0 failed** in `694.68ms` (including `m34_baileys_post_pairing_catalog.test.ts`, `baileys_guard.test.ts`, and `m32_1_corrected_roles_guard.test.ts`).
- **M34 Secret Scan:** **0 matches** across new M34 modules and tests.

---

## 4. Operator Controlled QR Pairing Checklist (When Ready & Authorized)

1. Ensure staging runtime `.env` sets `BICONNECT_ENVIRONMENT=staging`, `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=true`, `BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true`, `BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`, `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_DIRECT_ADAPTER_TEST_SENDER=6285121114667`, `BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT=6285899221961`.
2. Start backend (`uvicorn app.main:app`) and direct adapter (`npm start`), temporarily disarm emergency stop ONLY for approved QR pairing, and call loopback `POST /v1/auth/pairing-code` with `{ "phone": "6285121114667", "consent_confirmed": true, "use_qr": true }`.
3. Scan QR on `6285121114667` (*WhatsApp > Linked Devices*). Upon `open`, the backend automatically initializes all 10 catalog SKUs without manual entry (`GET /health/whatsapp/catalog` confirms `catalog_initialized: true`, `catalog_package_count: 10`).
4. Keep `live_messaging_authorized=False` / emergency stop armed until a separate scoped live-reply pilot approval is granted.
