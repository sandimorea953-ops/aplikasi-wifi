# BiConnect M32.2 — Official-Channel `MockTransport` End-to-End Verification

- **Milestone:** `M32.2 — Official WhatsApp Channel Recovery & Live Pilot Readiness`
- **Execution Mode:** **Offline `MockTransport` + DOKU Sandbox + Mock Ruijie ONLY** *(Zero live WhatsApp messages sent)*
- **Verified Roles:** Customer `6285899221961` -> Bot `6285121114667` (`phone_number_id=632034683334775` / `cmvua5domzxbljk9gl7u598tx`)

---

## 1. Synthetic Official-Channel Customer Journey Verified

Covered end-to-end in [test_m32_2_official_channel_recovery.py](file:///c:/Users/CYBORG/BiConnect/backend/tests/test_m32_2_official_channel_recovery.py) (`test_04`) and [test_m32_1_corrected_roles_mock.py](file:///c:/Users/CYBORG/BiConnect/backend/tests/test_m32_1_corrected_roles_mock.py) (`test_01`–`test_04`):

1. **Inbound (`Halo`) -> API.CO.ID Staging Webhook:** Verified `X-Webhook-Signature` HMAC-SHA256, bot device identity (`cmvua5domzxbljk9gl7u598tx`), customer allowlist (`6285899221961`), SQLite WAMID dedup, and `CustomerSessionRouter` `MENU_REPLY` (`outbound_status=MOCK_DISPATCHED`).
2. **Ten-Package Catalog Inspection (`Paket` -> `#10` -> `Beli`):** Routed through `/webhooks/staging/meta` (`X-Hub-Signature-256`, `phone_number_id=632034683334775`) with `httpx.MockTransport`; verified all `10` canonical `BOT_*` packages (`BOT_8JAM_2GB`..`BOT_3AKUN_200GB`) rendered cleanly and selection `#10` created synthetic `OrderSnapshot` for `BOT_3AKUN_200GB` (`Rp200,000`).
3. **Payment Authorization & Unpaid Fulfillment Guard:** Unpaid customer `"konfirmasi"` claim produced zero vouchers; overpayment (`Rp999,000`) rejected `HTTP 409` (`FULFILLMENT_MISMATCH`); authenticated DOKU sandbox webhook (`/api/v1/payments/doku/notify` with exact `200000`) fulfilled strictly `1` synthetic mock voucher (`204800` MB, `43200` min, `3` devices).
4. **Notification Outbox & Restart Recovery:** `BiConnectOutboxWorker.process_once()` dispatched `1` notification via `MockTransport` addressed strictly to `6285899221961`, second tick scanned `0` (no double send), and clearing in-memory staging sessions preserved `PAID` order + voucher lookup on `"Status"`.
5. **Security & Role Negative Guards (`test_03`):** Rejected plain HTTP forwarded proto (`403`), invalid HMAC (`403`), nonce replay (`409`), duplicate WAMID (`duplicate`), revoked customer `62895618314660` (`403`), bot-as-customer `6285121114667` (`403`), unlisted customer (`403`), wrong bot `phone_number_id` (`403`), `STOP_SALE=true` purchase block (`STOP_SALE_BLOCKED`), and empty Meta PILOT allowlist (`0` dispatches).

---

## 2. Full Post-Edit Regression Counts

| Suite / Command | Discovered | Executed | Pass | Fail | Error | Skip | Exit Code | Notes |
|---|---|---|---|---|---|---|---|---|
| **Full Backend + Ephemeral `postgres:17`** (`run_all_backend_tests.py`, `130` modules) | `1469` | `1467` | **`1467`** | `0` | `0` | `2` | `0` | All PG `17` companion tests executed & passed (`838.33s`); `2` skips are Windows symlink tests (`test_api_co_id_webhook_capture`, `test_capture_secret_file`). |
| **`whatsapp-direct-adapter`** (`npm --prefix whatsapp-direct-adapter test`) | `37` | `37` | **`37`** | `0` | `0` | `0` | `0` | Confirms `6285121114667` Baileys hard-block & mock flow. |
| **`admin-dashboard` unit & typecheck** | `38` | `38` | **`38`** | `0` | `0` | `0` | `0` | Build & unit checks passed. |
| **`public-web` unit, typecheck & catalog parity** | `4 + 10` | `4 + 10` | **`4 + 10`** | `0` | `0` | `0` | `0` | `check-catalog.mjs` Python launcher blocked by Windows venv `ENOENT`; parity verified `CATALOG_PARITY_OK 10` directly with Python. |
| **Source Secret Scan** (`475` files) | `475` | `475` | `475` | `0` live leaks | — | — | `0` | Zero live tokens, API keys, or private keys in source/docs/templates. |

> [!NOTE]
> Browser UI Playwright tests (`public-web` `57/57`, `admin-dashboard` `90/90`) were not re-executed during M32.2 because no frontend/UI code changed; all M32.2 changes were backend configuration, webhook security, readiness checks, and backend tests.
