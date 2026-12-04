# BICONNECT M32 — FULL WHATSAPP CONVERSATION & INBOUND BRIDGE E2E

**Document Identifier:** `BICONNECT_M32_FULL_WHATSAPP_CONVERSATION_E2E.md`  
**Milestone:** `M32 — Phases C, D & H Conversation FSM and Inbound Bridge Verification`  
**Verification Classification:** **`MOCK_VERIFIED`** *(Automated MockTransport + ASGI TestClient + Loopback Bridge)* | Live Baileys Handset: **`NOT_EXECUTED`** (`REQUIRES_OPERATOR_APPROVAL`)

---

## 1. Customer Intent Coverage (Phase C — **`VERIFIED`**)

Verified via [`test_m32_complete_e2e_and_pilot.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_m32_complete_e2e_and_pilot.py) against canonical `BOT_PACKAGES` (`10` SKUs):

| Intent / Input | Observed State Transition & Reply Phase | Classification |
|---|---|---|
| `Halo` / `MENU` | `MENU` -> `MENU_REPLY` (`8` interactive main menu items) | **`VERIFIED`** |
| `Paket` | `CATALOG` -> `PACKAGES_REPLY` (displays all `10` BOT SKUs `Rp5,000`–`Rp200,000` with `1/2/3 HP`) | **`VERIFIED`** |
| Menu selection `#10` (`BOT_3AKUN_200GB`) & SKU `BOT_1HARI_5GB` | `PACKAGE_DETAIL` -> `DETAIL_REPLY` (fixed previous `range(1, 9)` truncation bug) | **`VERIFIED`** |
| `Beli` / `konfirmasi` | `PURCHASE` -> `BUY_SIMULATION_REPLY` / `WAITING_PAYMENT` (stages immutable snapshot, does NOT mark `PAID`) | **`VERIFIED`** |
| `Cek Pesanan` / `Status` | `ORDER_STATUS` -> `ORDER_STATUS_REPLY` (reads authoritative latest order & paid voucher) | **`VERIFIED`** |
| `Cek Voucher` | `VOUCHER_LIST` -> `VOUCHER_LIST_REPLY` (lists owned active/queued vouchers & devices) | **`VERIFIED`** |
| `Bantuan` | `SUPPORT` -> `SUPPORT_REPLY` | **`VERIFIED`** |
| Unknown command / Duplicate msg ID / Restart | Safe fallback, `duplicate=True` via `inbound_wamid_dedup`, seamless state/order restore via `customer_sessions` | **`VERIFIED`** |

---

## 2. Experimental Baileys & Direct Adapter Inbound Bridge (Phase D — **`MOCK_VERIFIED`**)

Verified in [`m32_inbound_and_pilot_auth.test.ts`](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/tests/m32_inbound_and_pilot_auth.test.ts) (`34/34 PASS` total adapter tests):

- **JID Normalization (`normalizeWhatsAppJid`):** Strips device suffixes (`:device`), converts `@s.whatsapp.net` and `@lid` (via `remoteJidAlt`) and `08...` -> `628...`.
- **Baileys Event Filtering (`handleMessagesUpsert`):** Accepts `upsert.type === 'notify'` DMs only; rejects history sync (`append`), self/echo (`fromMe: true`), groups (`@g.us`), `status@broadcast`, and `@newsletter`.
- **Restricted Media Handling (`extractBaileysInboundContent`):** Fails closed on `imageMessage`, `videoMessage`, `audioMessage`, `documentMessage`, `stickerMessage` (`REJECTED_UNSUPPORTED_MEDIA`) without downloading blobs or invoking bot orders.
- **Adapter Security Gates:** HMAC-SHA256 + `X-Service-Auth` + replay nonces + sender allowlist + revoked sender hard-block + per-sender inbound rate limiting + SQLite durable `inbound_events` deduplication + emergency stop file kill switch.
- **Baileys Policy Risk Notice:** Baileys is an **unofficial reverse-engineered WhatsApp Web client**, carries **account restriction/ban risk**, and must never be used for commercial production broadcasts; official Meta Cloud / Business Platform API remains required for commercial messaging.
