# BiConnect M34.2 — Operator QR Pairing Execution Report

**Timestamp:** `2026-12-02T08:56:15Z` (`2026-12-02T15:56:15+07:00`)  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Target Bot Number:** `6285121114667`  
**Test Customer Number:** `6285899221961`  
**Verdict:** **`M34_2_PAIRING_WAITING_FOR_SCAN`**

---

## 1. Executive Summary

BiConnect M34.2 completed safety verification, implemented and unit-tested a strictly scoped, self-expiring `PAIRING_ONLY_QR` authorization window (`whatsapp-direct-adapter`), started the local staging FastAPI backend (`127.0.0.1:8000`) and WhatsApp Direct Adapter (`127.0.0.1:8788`), verified emergency stop outbound protection (`503 EMERGENCY_STOP_ACTIVE`) both before and during pairing authorization, and successfully obtained an authentic live Baileys QR code (`QR_PAIRING_ISSUED`) for `6285121114667`.

**Pairing is NOT yet complete.** Operator QR scan on the official WhatsApp Business device (`085121114667`) is required before `connection.update -> open` can be verified and the 10-package conversational catalog automatically initializes.

---

## 2. Safety & Historical Record Preservation Verified

| Check | Result | Evidence |
|---|---|---|
| Emergency Stop File | **ACTIVE (Preserved)** | `.private/api-co-id-pilot.stop` (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`), never deleted or modified |
| Historical M30.4 Trials | **PRESERVED (`EXHAUSTED`)** | `.private/whatsapp-direct-adapter/adapter.sqlite` retains `TRIAL-M30-4-001` & `TRIAL-M30-4-002` (`EXHAUSTED`, `SENT: 2`) |
| `STOP_SALE` | **`true`** | Confirmed in `GET http://127.0.0.1:8000/health/whatsapp` (`"stop_sale_enabled": true`) |
| `LIVE_WRITES_DISABLED` | **`true`** | Confirmed in `GET http://127.0.0.1:8000/health/whatsapp` (`"live_writes_disabled": true`) |
| `DOKU_MODE` | **`sandbox`** | Confirmed via `m34_1_preflight.py` (`"doku_mode": "sandbox"`, `"doku_production_enabled": false`) |
| `RUIJIE_MODE` | **`mock`** | Confirmed via `m34_1_preflight.py` (`"ruijie_mode": "mock"`, `"ruijie_production_enabled": false`) |
| `BAILEYS_LIVE_OUTBOUND_AUTHORIZED` | **`false`** | Confirmed in `m34_1_adapter.env` & `/health/whatsapp` (`"outbound_messaging_enabled": false`, `"inbound_processing_enabled": false`) |
| Auto-Reply Inbound | **`false`** | `BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND=false` enforced in adapter process |
| Outbound Dispatch Probe | **BLOCKED (`503`)** | Live `POST http://127.0.0.1:8788/v1/messages/outbound` with valid HMAC while `PAIRING_ONLY_QR` active returned `503 EMERGENCY_STOP_ACTIVE` |
| Unrelated / Production Listeners | **NONE** | Only `127.0.0.1:8000` (FastAPI) and `127.0.0.1:8788` (Direct Adapter) bound locally |

---

## 3. Scoped `PAIRING_ONLY_QR` Implementation & Bug Fixes

To permit QR pairing without weakening `.private/api-co-id-pilot.stop` or relaxing outbound blocks:

1. **SQLite Pairing-Only Lease (`whatsapp-direct-adapter/src/store.ts`):**
   - Added `pairing_authorizations` table (`PAIRING_ONLY_QR` mode only).
   - Strictly rejects any target phone other than `6285121114667`.
   - Enforces bounded TTL (`30..600` seconds, auto-expires cleanly) and records audit events (`PAIRING_ONLY_AUTHORIZATION_GRANTED`, `PAIRING_ONLY_AUTHORIZATION_CLOSED`, `PAIRING_ONLY_AUTHORIZATION_EXPIRED`).
2. **Loopback Auth Controls & Guard Fix (`whatsapp-direct-adapter/src/server.ts`, `src/transport/interface.ts`):**
   - Added authenticated loopback routes `POST /v1/auth/pairing-authorization`, `POST /v1/auth/pairing-authorization/close`, and `GET /v1/auth/pairing-qr`.
   - Updated `handlePairingCode` so `EMERGENCY_STOP_ACTIVE` permits `use_qr: true` for `6285121114667` **only** when a valid `PAIRING_ONLY_QR` grant is active, while `handleOutbound` and `processInboundEvent` still fail closed on `.private/api-co-id-pilot.stop`.
   - Fixed `handlePairingCode` timeout handling so timeouts return `504 PAIRING_QR_TIMEOUT` instead of falsely returning `status: 'CONNECTED'`.
   - Auto-closes active `PAIRING_ONLY_QR` grants upon `connection.update -> open` or identity mismatch.
3. **Baileys Live Version Resolution & Socket Race Fix (`whatsapp-direct-adapter/src/transport/baileys_transport.ts`):**
   - Resolved WhatsApp Web version via `fetchLatestBaileysVersion()` (`[2, 3000, 1056491763]`) with fallback safety, preventing immediate server closes caused by Baileys' bundled `[2, 3000, 1043857760]`.
   - Guarded `socket.ev` handlers with `if (this.socket !== sock) return;` so closing an older socket instance cannot mark a new socket stopped.
4. **Verification:**
   - Added [m34_2_pairing_only_auth.test.ts](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/tests/m34_2_pairing_only_auth.test.ts).
   - Re-ran full Node adapter suite: `42` tests, `42` passed, `0` failed (`node --experimental-strip-types --test whatsapp-direct-adapter/tests/*.test.ts`).

---

## 4. Current Live Pairing & Health State

- **Adapter Pre-Grant Check (`POST /v1/auth/pairing-code`):** `503 EMERGENCY_STOP_ACTIVE`
- **Scoped Grant Issued (`POST /v1/auth/pairing-authorization`):** `201 ACTIVE` (`PAIR-ONLY-1796201766556-65d67523`, `target_masked: 628***4667`, `outbound_blocked: true`, `expires_at: 2026-12-02T09:01:06.556Z`)
- **Outbound Safety Probe (`POST /v1/messages/outbound`):** `503 EMERGENCY_STOP_ACTIVE`
- **QR Issuance (`POST /v1/auth/pairing-code`):** `200 QR_PAIRING_ISSUED` (`sender_masked: 628***4667`)
- **Ephemeral QR Display Location (outside repo/docs):** `C:\Users\CYBORG\.gemini\antigravity\brain\ffe36fa7-11fc-4f64-a3c9-16f875269ce6\baileys_qr_pairing.png`

### Endpoint Snapshots Before Operator Scan
- `GET http://127.0.0.1:8788/health`: `"status":"ok"`, `"mode":"EXPERIMENTAL_BAILEYS"`, `"transport_status":"PAIRING_REQUIRED"`, `"authenticated_phone_masked":"[NONE]"`, `"pairing_only_auth_active":true`, `"emergency_stop_active":true`, `"production_blocked":true`
- `GET http://127.0.0.1:8000/health/whatsapp`: `"provider":"baileys"`, `"connection_status":"DISCONNECTED"`, `"authenticated_bot_number":null`, `"catalog_initialized":false`, `"catalog_package_count":0`, `"stop_sale_enabled":true`, `"live_writes_disabled":true`, `"emergency_stop_active":true`, `"outbound_messaging_enabled":false`

---

## 5. Next Required Operator Actions

1. On the phone running **WhatsApp Business (`085121114667`)**, open **Settings / Menu -> Linked Devices -> Link a Device**.
2. Scan the active QR code displayed in chat (or open `baileys_qr_pairing.png`).
3. Confirm in this conversation once scanned (or ask to refresh the QR if WhatsApp's ~60s QR window expired before scanning) so BiConnect verifies `connection.update -> open`, `authenticated_bot_number=6285121114667`, automatic 10-package catalog initialization (`GET /health/whatsapp/catalog`), and closes the temporary pairing authorization.
