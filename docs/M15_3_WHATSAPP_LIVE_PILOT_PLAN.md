# BiConnect M15.3 — WhatsApp Automated Live Pilot Execution Plan

**Document Version:** 2.0.0 (Post-Discovery Update)  
**Target Milestone:** M15.3 — WhatsApp Automated Live Pilot  
**Author:** Google Antigravity DevSecOps & Integration Engineering Team  
**Status:** `READY FOR OPERATOR AUTHORIZATION`  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**VPS:** `biconnectadmin@139.190.99.196` (`/opt/biconnect`)  
**Public Ingress:** `https://api.biconnect.click`  

---

## 1. Objectives & Scope Boundaries

### Primary Objective
Enable the BiConnect WhatsApp bot to run autonomously 24/7 on the production VPS, handling inbound customer messages and dispatching authentic interactive replies via **API.CO.ID** without requiring a laptop or local agent process to remain active.

### Absolute Safety Boundaries
The live pilot is strictly restricted by the following immutable production gates:
- `BICONNECT_STOP_SALE_ENABLED=true`: No real orders can be booked.
- `BICONNECT_RUIJIE_MODE=mock`: Zero write operations to Ruijie Cloud; no live vouchers issued.
- `BICONNECT_DOKU_MODE=sandbox`: Zero live payment transactions.
- **Single-Recipient Allowlist:** Outbound messages will **only** be sent to the authorized operator test handset (`628956***4660`). All other numbers are acknowledged with `HTTP 200` (`outbound: "blocked_allowlist"`) without mutating customer state or sending messages.
- **Budget & Rate Limits:** Capped at `BICONNECT_API_CO_ID_PILOT_MAX_REPLIES=5` with windowed rate limiting (max 3 sends per 60s).
- **Time-Bounded Authorization:** Runtime expires automatically in 1 hour (`BICONNECT_API_CO_ID_EXPIRES_AT`).
- **Emergency Kill Switch:** Immediate suppression via filesystem stop-file (`api-co-id-pilot.stop`).

---

## 2. End-to-End Architecture & Call Flow

```
+---------------------------------------------------------------------------------------------------+
|                                  BICONNECT 24/7 PILOT CALL FLOW                                   |
+---------------------------------------------------------------------------------------------------+

[ Authorized Tester Handset ] (+628956***4660)
         |
         | (1) Inbound WhatsApp ("Halo")
         v
[ WhatsApp Infrastructure (Meta) ]
         |
         v
[ API.CO.ID Gateway (chat.api.co.id) ]
         |
         | (2) HTTPS POST /webhooks/api-co-id/native
         |     Header: X-Webhook-Signature (HMAC-SHA256)
         v
[ Cloudflare Tunnel / Edge ] (api.biconnect.click)
         |
         v
[ Nginx Reverse Proxy ] (127.0.0.1:8794 -> 8792)
         |
         v
[ FastAPI Backend ] (biconnect-backend.service : 8792)
         |
         +--> [ Verify HMAC-SHA256 against BICONNECT_API_CO_ID_WEBHOOK_SECRET ]
         |      - Fail closed (HTTP 403) on missing/invalid signature
         |
         +--> [ Check Allowlist against BICONNECT_API_CO_ID_TEST_RECIPIENT ]
         |      - If non-allowlisted: HTTP 200, status "IGNORED_OUTSIDE_ALLOWLIST"
         |
         +--> [ WAMID & Raw Alias Deduplication ]
         |      - Atomic check; duplicate returns HTTP 200, status "duplicate"
         |
         +--> [ Enqueue to Encrypted Inbox Table (Fernet BICONNECT_API_CO_ID_QUEUE_KEY) ]
                - Returns HTTP 200 {"status": "RECEIVED"} to API.CO.ID within <500ms
                         |
                         v
[ Background Worker Daemon ] (biconnect-worker.service : 5-second polling loop)
         |
         +--> [ process_worker_once() ]
         |
         +--> [ prepare_one() ]
         |      - Decrypts inbox item
         |      - Validates session state & interactive context (anti-tamper / anti-stale)
         |      - Composes next interactive list/button wire payload (native_information.py)
         |      - Enqueues to encrypted api_co_id_pilot_outbox ("PENDING")
         |
         +--> [ send_one() ]
         |      - Checks budget & windowed rate limit
         |      - Acquires exclusive sender lease (channel_registry.py)
         |      - Dispatches HTTPS POST to https://chat.api.co.id/api/v1/public/messages/send
         |      - On HTTP 200: marks status "SENT_INTERACTIVE"
         |      - On HTTP 400/422 (provider rejection): sends fallback plain text ("SENT_TEXT_FALLBACK")
         |      - On HTTP 429: schedules exponential backoff ("RETRY")
         |      - On Timeout / Network Error: marks "UNKNOWN" (NEVER auto-retries ambiguous sends)
         v
[ API.CO.ID Gateway ]
         |
         v
[ Authorized Tester Handset ] (Receives WhatsApp Interactive Menu / Buttons)
```

---

## 3. Verified Provider Webhook & Credential State

1. **Permanent Webhook Discovery:**
   - **Webhook ID:** `cmwgh1u3g3d50kd0m6h45fdpu`
   - **Name:** `Konfigurasi webhook permanen`
   - **Registered URL:** `https://api.biconnect.click/webhooks/api-co-id/native`
   - **Provider Status:** `active` (`is_active: true`)
   - **Subscribed Events:** `['message.received']`
   - **Creation Timestamp:** `2026-11-14 13:59:02 UTC`
2. **Permanent Webhook Secret:**
   - Successfully provisioned into `/etc/biconnect/biconnect.env` via `install_api_co_id_webhook_secret.ps1` at `2026-11-14 13:59:13 UTC`.
   - Length: 43 characters; mode: `0600`; owner: `root:root`.
   - Verified backup: `/var/backups/biconnect/config/biconnect.env.webhook-secret-20261114T135913Z-103030.bak`.
3. **API Key Credential:**
   - Installed at `/etc/biconnect/api-co-id-api-key` (mode `0600`, owner `root:root`, length 56).
   - Proven identical to local configuration; authenticated successfully against official provider endpoints.

---

## 4. Controlled Activation Procedure (One-Command Execution)

Upon operator approval, Antigravity executes the activation sequence via the tested activator script `deploy/scripts/activate_api_co_id_pilot.py` on the VPS:

```bash
sudo /opt/biconnect/venv/bin/python /opt/biconnect/current/backend/deploy/scripts/activate_api_co_id_pilot.py \
    --approval-ref "M15.3-OPERATOR-APPROVAL-20261114" \
    --consent-ref "TESTER-62895618314660-CONSENT" \
    --duration-minutes 60 \
    --max-replies 5
```

### What This Command Executes Atomically:
1. Validates API key and environment file.
2. Creates timestamped backup of `/etc/biconnect/biconnect.env` in `/var/backups/biconnect/config/`.
3. Generates fresh durable queue encryption key (`BICONNECT_API_CO_ID_QUEUE_KEY`) if absent.
4. Injects API key, allowlist (`62895618314660`), sender (`6285121114667`), phone ID (`cmvua5domzxbljk9gl7u598tx`), approval reference, consent reference, and 1-hour expiration timestamp (`BICONNECT_API_CO_ID_EXPIRES_AT`).
5. Sets `BICONNECT_API_CO_ID_MODE=PILOT`, `BICONNECT_API_CO_ID_NATIVE_ENABLED=true`, `BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE=PILOT`.
6. Removes emergency stop-file `/var/lib/biconnect/api-co-id-pilot.stop` if present.
7. Performs atomic file replace of `/etc/biconnect/biconnect.env` with permissions `0600` (root:root).
8. Restarts systemd units: `systemctl restart biconnect-backend.service biconnect-worker.service`.
9. Verifies `/health` and worker heartbeat record `PILOT_INFORMATION_ONLY`.

---

## 5. Controlled Operational Test Scenarios (12 Core Tests)

All tests are conducted exclusively using the authorized tester handset (`628956***4660`):

| # | Test Scenario | Trigger / Handset Action | Expected System Behavior | Verification Point |
|---|---|---|---|---|
| **1** | **Greeting & Main Menu** | Send `"Halo"` via WhatsApp | Bot auto-replies with WhatsApp Native Interactive List containing 8 main services. | Outbox status: `SENT_INTERACTIVE`, Menu displays 8 services. |
| **2** | **Package Catalog Browsing** | Select `"Beli Voucher WiFi"` | Bot auto-replies with Interactive List of 8 canonical packages (`8JAM_2GB` to `30HARI_190GB_3HP`). | Catalog displays correct prices (Rp6.000 to Rp200.000) and durations. |
| **3** | **Package Detail & Buttons** | Select `"8JAM_2GB"` | Bot displays package details (Rp6.000, 8 Jam, 2 GB, 5 Mbps) with Native Reply Buttons. | Buttons: `"Beli Sekarang"`, `"Katalog"`, `"Batal"`. |
| **4** | **Stop-Sale Guardrail** | Click `"Beli Sekarang"` | Bot responds gracefully that sales are currently in maintenance/simulation mode (`STOP_SALE`). | Zero order records created in database; zero payment URL generated. |
| **5** | **Check Quota & Duration** | Select `"Cek Kuota & Masa Aktif"` | Bot responds with voucher status check prompt or no active voucher message. | Accurate voucher-only query without customer login account. |
| **6** | **Device Management (Unbind)** | Select `"Kelola Perangkat"` | Bot displays device status / unbind ticket instructions. | Respects Ruijie unbind policy; masked MAC address representation. |
| **7** | **Admin Support Contact** | Select `"Bantuan Admin"` | Bot provides customer care contact and operating hours. | Informational contact details delivered. |
| **8** | **FAQ & Guide** | Select `"FAQ & Panduan"` | Bot returns hotspot connection guide and login instructions. | Text response formatted clearly with Markdown. |
| **9** | **Duplicate Inbound Suppression** | Rapidly send duplicate message | Second webhook returns `HTTP 200` (`status: "duplicate"`). | Zero duplicate outbound messages dispatched; outbox count unchanged. |
| **10** | **Unauthorized Sender Rejection** | Send message from unauthorized number | Webhook returns `HTTP 200` (`status: "ok"`, `outbound: "blocked_allowlist"`). | Zero customer state mutated; zero outbound messages dispatched. |
| **11** | **Forged / Stale Selection** | Re-click old button after menu change | Selection rejected fail-closed with `REJECTED_SELECTION`. | Anti-tamper verification prevents state corruption. |
| **12** | **Emergency Stop Test** | Touch `/var/lib/biconnect/api-co-id-pilot.stop` | All outbound activity halts immediately with `HTTP 503`. | Filesystem check halts worker without needing database access. |

---

## 6. Emergency Stop & Rollback Runbook

### Immediate Emergency Stop (Zero Downtime)
If unexpected behavior, rate limiting, or anomalies occur:
```bash
sudo touch /var/lib/biconnect/api-co-id-pilot.stop
```
*Effect:* Immediately stops all outbound sending and rejects new webhooks with `HTTP 503`.

### Rollback to Production MOCK Mode
To permanently revert to MOCK standby:
```bash
sudo sed -i 's/BICONNECT_API_CO_ID_MODE="PILOT"/BICONNECT_API_CO_ID_MODE="MOCK"/' /etc/biconnect/biconnect.env
sudo sed -i 's/BICONNECT_API_CO_ID_NATIVE_ENABLED="true"/BICONNECT_API_CO_ID_NATIVE_ENABLED="false"/' /etc/biconnect/biconnect.env
sudo sed -i 's/BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE="PILOT"/BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE="OFF"/' /etc/biconnect/biconnect.env
sudo systemctl restart biconnect-backend.service biconnect-worker.service
```
*Data Safety:* Production database `/var/lib/biconnect/customer_vault.sqlite` is never deleted, modified, or restored from old snapshots during rollback.
