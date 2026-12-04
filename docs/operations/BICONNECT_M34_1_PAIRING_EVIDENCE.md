# BICONNECT M34.1 — QR PAIRING PREPARATION & CONNECTION EVIDENCE

**Date:** 2026-12-02  
**Milestone:** M34.1  
**Target Bot Number:** `6285121114667` (`085121114667`)  
**Pairing Status:** **`PAIRING_PENDING_OPERATOR`** (Zero automated pairing performed; zero QR secrets logged)

---

## 1. Non-Destructive QR Pairing Environment Prepared

Isolated configuration created at `.private/whatsapp-direct-adapter/m34_1_adapter.env` (keys stored strictly outside git/reports and never printed):
- `BICONNECT_ENVIRONMENT=staging`
- `WHATSAPP_PROVIDER=baileys`
- `BICONNECT_DIRECT_ADAPTER_MODE=EXPERIMENTAL_BAILEYS`
- `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=true`
- `BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true`
- `BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`
- `BICONNECT_DIRECT_ADAPTER_TEST_SENDER=6285121114667`
- `BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT=6285899221961`
- `BICONNECT_DIRECT_ADAPTER_DB_PATH=.private/whatsapp-direct-adapter/m34_1_adapter.sqlite`
- `BICONNECT_DIRECT_ADAPTER_SESSION_PATH=.private/whatsapp-direct-adapter/session_m34_1_6285121114667`
- `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_RUIJIE_MODE=mock`

---

## 2. Actual Live Pairing Evidence (Current State)

| Field | Current Observed Value | Notes |
|---|---|---|
| **Actual Paired Number** | `NONE` (Unpaired) | `.private/whatsapp-direct-adapter/session_m34_1_6285121114667/creds.json` does not exist yet |
| **Connection Status** | `DISCONNECTED` (`OFFLINE_NOT_RUNNING`) | Both `127.0.0.1:8000` and `127.0.0.1:8788` stopped; `.private/api-co-id-pilot.stop` active |
| **Mock QR State Machine Verification** | **PASS** | Verified in `m34_1_preflight_and_pilot.test.ts`: returns `503 EMERGENCY_STOP_ACTIVE` while stop file active, `QR_PAIRING_ISSUED` once operator explicitly lifts temp lock, and rejects wrong account `!= 6285121114667` on `connection.update` |

---

## 3. Operator Hands-On Pairing Instructions (When Ready to Pair `085121114667`)

1. Start local staging FastAPI backend on `127.0.0.1:8000` using `BICONNECT_ENVIRONMENT=staging`, `WHATSAPP_PROVIDER=baileys`, `BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true`, `BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`, `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`.
2. Start the Node Direct Adapter (`whatsapp-direct-adapter`) loaded with `.private/whatsapp-direct-adapter/m34_1_adapter.env`.
3. Only for the duration of QR scanning, temporarily suspend the pairing block or set a staging stop-free pairing window, then request loopback `POST http://127.0.0.1:8788/v1/auth/pairing-code` with `{"phone": "6285121114667", "consent_confirmed": true, "use_qr": true}`.
4. On the WhatsApp Business handset managing **`085121114667`**, open **Linked Devices -> Link a Device** and scan the QR code.
5. Re-arm `.private/api-co-id-pilot.stop` immediately afterward and inspect `GET /health/whatsapp/catalog` (`authenticated_bot_number=6285121114667`, `catalog_initialized=true`, `outbound_messaging_enabled=false`).
