# BiConnect M34.3 — Baileys Connected Session Forensic Diagnosis & Recovery Report

**Timestamp:** `2026-12-02T10:14:30Z` (`2026-12-02T17:14:30+07:00`)  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Authenticated Bot Number:** `6285121114667`  
**Test Customer Number:** `6285899221961`  
**FINAL VERDICT:** **`M34_3_CONNECTED_CATALOG_READY`**

---

## 1. Executive Summary

Forensic inspection confirmed that operator QR scanning on WhatsApp Business number **`6285121114667`** succeeded cleanly at `2026-12-02T08:57:20.708Z` (`15:57:20+07:00`), writing linked-device session credentials into `.private/whatsapp-direct-adapter/session_m34_1_6285121114667` without unlinking or resetting the device.

BiConnect's detection and recovery pipeline had three real operational/code gaps:
1. **`creds.registered === false` restart blindness (`whatsapp-direct-adapter/src/transport/baileys_transport.ts`):** Under Baileys `7.0.0-rc14` QR Linked Devices pairing, `creds.json` populates `creds.me.id = "6285121114667:1@s.whatsapp.net"` while `creds.registered` stays `false`. `BaileysTransport.initialize()` previously checked `if (raw.registered)` alone, causing restarts to fall back to `PAIRING_REQUIRED` instead of reconnecting the valid existing session.
2. **Missing safe backend reconciliation & silent webhook drop (`whatsapp-direct-adapter/src/server.ts`):** `AdapterServer` previously sent `connection-update` webhooks once and swallowed failures (`catch {}`) with no retry or authenticated reconciliation endpoint (`POST /v1/connection/reconcile`). If FastAPI (`127.0.0.1:8000`) was offline or restarted after Node (`127.0.0.1:8788`), backend status remained stale `DISCONNECTED`.
3. **Preflight detection gap (`backend/app/services/m34_1_preflight.py`):** Check 2 only checked `creds.json` existence without parsing non-secret `me.id` JID normalization (`6285121114667:1@s.whatsapp.net` -> `6285121114667`) alongside `registered: false`. Also during M34.2 handoff, the operator scanned asynchronously between turns while the prior turn's static report still read `M34_2_PAIRING_WAITING_FOR_SCAN`.

All defects were fixed cleanly without generating another QR, unlinking WhatsApp, deleting credentials, or clearing SQLite records. A graceful restart of the Direct Adapter reconnected automatically using the preserved `session_m34_1_6285121114667` credentials, reconciled with FastAPI over signed loopback HTTP, and verified **`OPEN`** + all **10** catalog packages active.

---

## 2. Active Processes, Session & Socket Verification (Live Runtime Evidence)

| Component | Process / PID | Listening Socket | Live Status |
|---|---|---|---|
| **FastAPI Staging Backend** | Python Uvicorn (`PID 26992`) | `127.0.0.1:8000` (`Listen`) | **`OPEN`** (`authenticated_bot_number: 6285121114667`, `catalog_initialized: true`, `catalog_package_count: 10`) |
| **WhatsApp Direct Adapter** | Node.js (`PID 18652`, single owner after graceful M34.3 restart from prior `PID 11000`) | `127.0.0.1:8788` (`Listen`) | **`CONNECTED`** (`socket_connected: true`, `authenticated_phone_masked: 628***4667`, `last_backend_sync_ok: true`) |
| **Active Session Directory** | `.private/whatsapp-direct-adapter/session_m34_1_6285121114667` | — | **Preserved** (`821` session state files; `creds.json` metadata: `me.id = "6285121114667:1@s.whatsapp.net"`, `me.lid = "114745050939477:1@lid"`, `platform = "smba"`, `registered = false`) |
| **Adapter Env Profile** | `.private/whatsapp-direct-adapter/m34_1_adapter.env` | — | `WHATSAPP_PROVIDER=baileys`, `BICONNECT_DIRECT_ADAPTER_MODE=EXPERIMENTAL_BAILEYS`, `BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true`, `BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false` |
| **Backend Vault DB** | `.private/whatsapp-direct-adapter/m34_2_backend_vault.sqlite` | — | `m34_lifecycle_state` row `id=1`: `connection_status='OPEN'`, `authenticated_bot_number='6285121114667'`, `catalog_initialized=1`, `catalog_package_count=10` |

---

## 3. Connection Event Trace & Reconciliation Audit

1. **QR Issuance (`08:56:06.562Z`):** `PAIRING_ONLY_QR_WINDOW_USED` (`PAIR-ONLY-1796201766556-65d67523`, `target_masked: 628***4667`).
2. **Post-Scan Baileys Handshake (`08:57:15.384Z` -> `08:57:20.708Z`):** Initial `close` stream restart -> `TRANSPORT_CONNECTION_UPDATE` (`connection: "open"`, `authenticated_masked: "628***4667"`, `session_valid: true`), followed immediately at `08:57:20.709Z` by `PAIRING_ONLY_AUTHORIZATION_CLOSED` (`reason: "AUTO_CLOSED_ON_OPEN"`).
3. **Background Keepalive Reconnect (`09:11:17.406Z` -> `09:11:21.022Z`):** Transient `close` -> automatic `open` with `6285121114667`, signed webhook delivered (`POST /webhooks/direct-adapter/connection-update 200 OK`).
4. **Graceful M34.3 Restart on Preserved Session (`10:06:09.632Z` -> `10:06:09.673Z`):** Repaired `BaileysTransport.initialize()` recognized `creds.me.id` (`registered: false`), connected socket cleanly without generating a QR, emitted real `connection.update -> open`, and synced backend (`BACKEND_CONNECTION_SYNC` `reason: "connection_update"`, `ok: true`, `status_code: 200`).
5. **On-Demand Reconciliation Check (`10:06:29.136Z`):** `POST http://127.0.0.1:8788/v1/connection/reconcile` returned `200 {"reconciled":true,"transport_status":"CONNECTED","authenticated_phone_masked":"628***4667","webhook_ok":true,"status_code":200,"reason":"RECONCILED_OPEN","emergency_stop_active":true}` (`BACKEND_CONNECTION_SYNC` `reason: "operator_reconcile"`, `ok: true`).

---

## 4. Catalog Activation & Health Endpoint Evidence

- **`GET http://127.0.0.1:8000/health/whatsapp` (`200 OK`):**
  - `provider`: `"baileys"`
  - `connection_status`: `"OPEN"`
  - `authenticated_bot_number`: `"6285121114667"`
  - `catalog_initialized`: `true`
  - `catalog_package_count`: `10`
  - `catalog_registry_checksum`: `"6f462ace6610a9aada1b9de763c30838fd3d9c22b873373947f3342e299284a9"`
  - `inbound_processing_enabled`: `true`
  - `outbound_messaging_enabled`: `false`
  - `stop_sale_enabled`: `true`
  - `live_writes_disabled`: `true`
  - `emergency_stop_active`: `true`
  - `states`: `PAIRED=true`, `CATALOG_INITIALIZED=true`, `CATALOG_MOCK_VERIFIED=true`, `LIVE_MESSAGING_AUTHORIZED=false`, `LIVE_MESSAGING_ACTIVE=false`
  - `commands_registered`: `["Halo", "Menu", "Paket", "Katalog", "Beli", "Cek Pesanan", "Cek Voucher", "Bantuan"]`
- **`GET http://127.0.0.1:8000/health/whatsapp/catalog` (`200 OK`):**
  - Confirmed 4 categories (`cat_harian`, `cat_mingguan`, `cat_bulanan`, `cat_multi`) and all **10** canonical SKUs: `BOT_8JAM_2GB` (5000), `BOT_1HARI_5GB` (10000), `BOT_3HARI_15GB` (20000), `BOT_7HARI_30GB` (30000), `BOT_14HARI_50GB` (50000), `BOT_30HARI_80GB` (80000), `BOT_30HARI_100GB` (100000), **`BOT_30HARI_150GB_1HP` (`135000`)**, `BOT_2AKUN_150GB` (150000), `BOT_3AKUN_200GB` (200000).
  - Zero Meta Cloud API, API.CO.ID, or Meta Commerce Manager calls.

---

## 5. Safety Posture & Historical Preservation

- **`STOP_SALE`:** `true`
- **`LIVE_WRITES_DISABLED`:** `true`
- **`DOKU_MODE`:** `sandbox`
- **`RUIJIE_MODE`:** `mock`
- **`BAILEYS_LIVE_OUTBOUND_AUTHORIZED`:** `false` (`outbound_messaging_enabled: false`, zero WhatsApp messages sent)
- **Emergency Stop:** `.private/api-co-id-pilot.stop` (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`) preserved active (`emergency_stop_active: true`).
- **Historical M30.4 Trials:** `.private/whatsapp-direct-adapter/adapter.sqlite` retains `TRIAL-M30-4-001` and `TRIAL-M30-4-002` (`EXHAUSTED`, `SENT: 2`) untouched.

---

## 6. Code Changes & Regression Tests Added

- [baileys_transport.ts](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/transport/baileys_transport.ts): Reconnects paired sessions when `creds.registered === false` and `normalizeWhatsAppJid(creds.me.id)` is populated (without faking `CONNECTED` from files); enforces JID identity check on startup and normalizes `sock.user?.id || creds.me?.id` uniformly; tracks `authenticatedJid`.
- [interface.ts](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/transport/interface.ts): Added `authenticatedJid` contract field.
- [server.ts](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/server.ts): Added audited `notifyBackendConnectionUpdate()`, safe live-socket `reconcileConnectionWithBackend()` + automatic retry timer when sync fails, authenticated `POST /v1/connection/reconcile` endpoint, and non-secret `/health` sync telemetry.
- [m34_1_preflight.py](file:///C:/Users/CYBORG/BiConnect/backend/app/services/m34_1_preflight.py): Updated Check 2 to inspect non-secret `creds.json` `me.id` matching `6285121114667` alongside `registered` flag.
- Regression Suites Added:
  - [m34_3_connection_recovery.test.ts](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/tests/m34_3_connection_recovery.test.ts)
  - [test_m34_3_jid_and_preflight.py](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_m34_3_jid_and_preflight.py)

### Verification Results (Post-Final-Edit)
- **Node Adapter Suite** (`node --experimental-strip-types --test whatsapp-direct-adapter/tests/*.test.ts`): **44 passed, 0 failed** (`0` skipped).
- **M34 Focused Python Suites** (`test_m34_1_pairing_and_pilot_gates.py`, `test_m34_baileys_post_pairing_catalog.py`, `test_m34_3_jid_and_preflight.py`): **10 passed, 0 failed**.
- **Full Backend Test Suite** (`backend/scripts/run_all_backend_tests.py`): **135 modules, 1647 discovered, 1424 executed, 1424 passed, 0 failed, 0 errors, 223 skipped** (architectural PostgreSQL companion skips).

---

## 7. Remaining Blockers

- **None for session connectivity or catalog activation.** Live outbound messaging remains intentionally locked (`BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`, `.private/api-co-id-pilot.stop` active, `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`) until a separate operator pilot approval is explicitly issued.
