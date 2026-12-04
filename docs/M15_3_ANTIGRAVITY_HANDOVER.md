# BiConnect M15.3 — Handover Report: Codex to Google Antigravity

**Date:** 2026-11-14 (Asia/Jakarta)  
**Author:** Google Antigravity Principal DevSecOps & Integration Engineering Team  
**Status:** `M15_3_LIVE_PILOT_READY — ACTIVATION_AWAITING_APPROVAL`  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**VPS:** `biconnectadmin@139.190.99.196` (`/opt/biconnect`)  
**Public Ingress:** `https://api.biconnect.click`  

---

## 1. Executive Summary & Handover Acceptance

Development and operational stewardship of the **BiConnect** platform have transitioned from **Codex** to **Google Antigravity**. Antigravity has adopted the verified codebase, runtime infrastructure, and production deployment pipeline without architectural disruption, unnecessary rewrites, or redundant rework.

The core objective of Milestone 15.3 is to establish end-to-end readiness for an automated WhatsApp Live Pilot via provider **API.CO.ID**, enabling the WhatsApp bot to operate autonomously 24/7 on the production VPS without laptop or operator dependency. The pilot is strictly scoped to an operator-controlled allowlisted handset (`628956***4660`), with `STOP_SALE=true`, `RUIJIE_MODE=mock`, and `DOKU_MODE=sandbox` actively enforced.

---

## 2. Production Baseline Verification

The live production state was audited and confirmed against verified deployment records:

| Component | Verified Production State | Evidence / Artifact |
|---|---|---|
| **Active Release** | `v2026.11.14-m15.2-20261114T120335Z-13851b8d53` | Symlink `/opt/biconnect/current`, 163 release files |
| **Artifact SHA-256** | `0ebecd5596a71a91ae20ffe6a004a94b5ca5fc92bda8d2b0c5c204a742b3616e` | Release archive & `MANIFEST.json` verified |
| **Rollback Release** | `v2026.11.11-m15.1-20261111T151946Z-deca77e946` | Preserved at `/opt/biconnect/releases/` |
| **Backend Service** | `biconnect-backend.service` (Active, Enabled) | Port `127.0.0.1:8792`, Uvicorn, `/health` & `/ready` HTTP 200 |
| **Worker Service** | `biconnect-worker.service` (Active, Enabled) | Durable outbox & reminder worker daemon, 5s tick |
| **Admin Dashboard** | Port `8793` (Active, Cloudflare Access protected) | HTTP 200 |
| **Ingress Proxy** | Nginx (Active, Enabled) | Reverse proxy `8794` -> `8792`, SSL/TLS termination |
| **Tunnel Provider** | Cloudflare Tunnel (`cloudflared.service`) | Ingress `https://api.biconnect.click` |
| **Diagnostic Port 8795** | Inactive, Disabled, Cleaned Up | Diagnostic unit disabled, capture secret removed |
| **Persistent Storage** | `/var/lib/biconnect/customer_vault.sqlite` | SQLite `PRAGMA integrity_check` = `ok` (16 tables) |
| **Worker Heartbeats** | Fresh heartbeat row active | Status: `OK`, Mode: `MOCK`, Consecutive Errors: `0` |

---

## 3. Inventory of Completed Work (Do Not Repeat)

The following 20 engineering deliverables completed by Codex have been audited, validated, and accepted without modification:

1. **Production VPS Infrastructure:** Hardened deployment at `/opt/biconnect`.
2. **Cloudflare Tunnel & Nginx Reverse Proxy:** Atomic rate limiting, security headers, WAF.
3. **Persistent SQLite Schema:** 16-table relational structure with WAL mode and busy timeout.
4. **Systemd Services:** Hardened units with `StartLimitIntervalSec=0`, `Restart=always`, `ProtectSystem=strict`.
5. **Deployment Rollback Mechanism:** Zero-downtime symlink switching with backward data compatibility.
6. **Durable WhatsApp Inbox & Outbox:** Atomic state transitions (`RECEIVED` -> `PREPARED` -> `SENDING` -> `SENT`).
7. **Persistent Customer Session Handling:** FSM session persistence across Uvicorn restarts.
8. **WAMID Deduplication:** Atomic TTL-backed deduplication in memory and SQLite (`inbound_wamid_dedup`).
9. **Pilot Allowlist Guardrails:** Strict single-recipient validation (`BICONNECT_API_CO_ID_TEST_RECIPIENT`).
10. **Outbound Retry Protection:** Exponential backoff with maximum attempt cutoff.
11. **Persistent Emergency Stop:** Dual-layer kill switch (filesystem touch-file + SQLite control flag).
12. **Authentic WhatsApp Text Message Capture:** Validated against production payloads.
13. **Authentic Native List Send & Reply Capture:** Schema-validated interactive list messages.
14. **Authentic Native Button Send & Reply Capture:** Schema-validated reply button envelopes.
15. **Inbound Interactive Payload Parser:** Full support for `data.raw.interactive.list_reply` and `button_reply`.
16. **Forged & Stale Selection Protection:** Strict session context validation (`ni.<context>.<action>`).
17. **Release Artifact Packaging:** Bytecode-excluded tarball packaging with SHA-256 manifests.
18. **M15.2 Production Release Deployment:** Verified healthy and active on VPS.
19. **Diagnostic Callback Cleanup:** Stale test URLs and temporary listeners completely dismantled.
20. **Diagnostic Receiver Cleanup:** Port 8795 closed, temporary secrets purged.

---

## 4. Phase A Findings: Webhook Discovery & Inventory Correction

A comprehensive read-only query of all registered webhooks via `https://chat.api.co.id/api/v1/public/webhooks` with full pagination inspection identified the exact registry on API.CO.ID, correcting previous incomplete observations:

| # | Webhook ID | Name | Registered Callback URL | Status | Created At (UTC) | Role |
|---|---|---|---|:---:|---|---|
| **1** | **`cmwgh1u3g3d50kd0m6h45fdpu`** | **Konfigurasi webhook permanen** | `https://api.biconnect.click/webhooks/api-co-id/native` | **ACTIVE** (`is_active: true`) | 2026-11-14 13:59:02 | **Official Permanent Production Webhook** |
| **2** | `cmwdcn2t8vvv4jk9gr6i98sl7` | Diagnostic Webhook BiConnect | `https://api.biconnect.click/webhooks/api-co-id/capture` | **DISABLED** (`is_active: false`) | 2026-11-12 09:32:17 | Former diagnostic listener (cleaned up) |
| **3** | `cmvxo1zx2t39jjk9geiifegm2` | BiConnect-Native-Interactive | `https://then-purple-cas-cholesterol.trycloudflare.com/webhooks/api-co-id/native` | **DISABLED** (`is_active: false`) | 2026-11-01 10:07:30 | Stale Quick Tunnel callback |

### Key Discovery Points
1. **Permanent Webhook Already Provisioned:** The permanent callback `https://api.biconnect.click/webhooks/api-co-id/native` was already created and verified by Codex on 2026-11-14. It is currently registered, points to the exact production domain, and is set to **active** on API.CO.ID.
2. **Zero Duplicate Creation Needed:** No new webhook registrations or edits are needed on API.CO.ID.
3. **Stale Quick Tunnels Ignored:** Old Quick Tunnel callbacks remain disabled and will not be re-enabled.

---

## 5. Phase B Findings: Permanent Webhook Secret Verified in Production

Investigation of the VPS configuration revealed that the permanent webhook secret was already installed following the creation of webhook `cmwgh1u3g3d50kd0m6h45fdpu`:

1. **Secret Provisioning Provenance:**
   - At `2026-11-14 13:59:02 UTC`, webhook `cmwgh1u3g3d50kd0m6h45fdpu` was created on API.CO.ID.
   - At `2026-11-14 13:59:13 UTC` (11 seconds later), `deploy/scripts/install_api_co_id_webhook_secret.ps1` was executed.
   - A root-only timestamped backup `/var/backups/biconnect/config/biconnect.env.webhook-secret-20261114T135913Z-103030.bak` was generated by `receive_api_co_id_webhook_secret.py`.
   - `BICONNECT_API_CO_ID_WEBHOOK_SECRET` was successfully installed into `/etc/biconnect/biconnect.env` (permissions `0600`, owner `root:root`, length 43 characters).
2. **Verification Without Secret Leakage:**
   - Automated inspect verified secret presence and length without displaying or logging secret content.
   - The receiver tool `/usr/local/sbin/biconnect-receive-api-co-id-webhook-secret` was automatically cleaned up after installation, leaving zero persistent binaries in `/usr/local/sbin`.
   - The API key file `/etc/biconnect/api-co-id-api-key` is also present on the VPS (`0600`, owner `root:root`, length 56 characters).

---

## 6. Phase C Findings: Durable Live Pilot Configuration

The runtime configuration required for durable `PILOT` mode is governed by `backend/app/core/config.py` and `backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`:

| Setting Key | Target Value / Format | Purpose | Status in Production |
|---|---|---|---|
| `BICONNECT_API_CO_ID_MODE` | `PILOT` | Activates bounded pilot pipeline | Ready to activate (`MOCK` currently) |
| `BICONNECT_API_CO_ID_NATIVE_ENABLED` | `true` | Enables native interactive routing | Ready to activate (`false` currently) |
| `BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE` | `PILOT` | Enforces durable SQLite webhook queue | Ready to activate (`OFF` currently) |
| `BICONNECT_API_CO_ID_API_KEY` | SecretStr | API.CO.ID Bearer token | Stored in `/etc/biconnect/api-co-id-api-key` (0600) |
| `BICONNECT_API_CO_ID_WEBHOOK_SECRET` | SecretStr | HMAC-SHA256 signing secret | Installed in `/etc/biconnect/biconnect.env` (0600) |
| `BICONNECT_API_CO_ID_PHONE_NUMBER_ID` | `cmvua5domzxbljk9gl7u598tx` | Provider phone number ID | Verified on provider |
| `BICONNECT_API_CO_ID_SENDER_E164` | `6285121114667` | WhatsApp Business sender | Verified on provider |
| `BICONNECT_API_CO_ID_TEST_RECIPIENT` | `62895618314660` | Single authorized pilot handset | Allowlist enforced |
| `BICONNECT_API_CO_ID_APPROVAL_REFERENCE` | String | Operator audit tracking | Formatted for activation |
| `BICONNECT_API_CO_ID_CONSENT_REFERENCE` | String | Tester consent tracking | Formatted for activation |
| `BICONNECT_API_CO_ID_EXPIRES_AT` | ISO 8601 UTC string | Time-bounded lease (1 hour) | Generated on activation |
| `BICONNECT_API_CO_ID_QUEUE_KEY` | Fernet URL-safe base64 | Encrypts pilot inbox, outbox, and sessions | Generated on activation |
| `BICONNECT_API_CO_ID_PILOT_DATABASE_PATH` | `/var/lib/biconnect/api-co-id-pilot.sqlite` | Isolated encrypted queue storage | Target directory ready (`0700`) |
| `BICONNECT_API_CO_ID_PILOT_STOP_FILE` | `/var/lib/biconnect/api-co-id-pilot.stop` | Filesystem emergency kill switch | Monitored by runtime |
| `BICONNECT_API_CO_ID_PILOT_MAX_REPLIES` | `5` | Maximum replies budget per session | Configured |
| `BICONNECT_API_CO_ID_OUTBOUND_LIMIT_MODE` | `LIMITED_PILOT` | Strict rate and budget limit guardrail | Configured |

---

## 7. Phase D Findings: Final Pre-Activation Validation

1. **Provider Connectivity:** Confirmed active via HTTPX with `HTTP 200 OK` on account and webhook endpoints.
2. **Permanent Webhook URL:** Confirmed exact match (`https://api.biconnect.click/webhooks/api-co-id/native`).
3. **HMAC Signature Contract:** Enforced on raw body bytes with fail-closed `HTTP 403`.
4. **Durable Queue & Worker:** Background worker (`biconnect-worker.service`) tick incorporates `process_worker_once()` every 5 seconds.
5. **Single-Tester Allowlist:** Masked recipient `628956***4660` enforced; all others return `200 OK` (`outbound: "blocked_allowlist"`) without writing state.
6. **Safety Flags:** `STOP_SALE=true`, `RUIJIE_MODE=mock`, `DOKU_MODE=sandbox` actively enforced.
7. **Emergency Stop:** Stop-file mechanism verified in unit tests.

### Security Exceptions & Caveats
- **API Key Security Exception:** Retained per operator's decision. File permissions (`0600`) and application allowlisting protect the key on the VPS, but do not mitigate external unauthorized use if the key was extracted during historic exposure. Key rotation remains a mandatory prerequisite before general public launch.
- **WAF Immunity Disclaimer:** HTTPX resolves the default Python `urllib` User-Agent block on Cloudflare edge, but does not provide permanent immunity against future Cloudflare WAF rule changes on the provider's side.

---

## 8. Test & Verification Evidence

All unit and integration tests executed in this session completed successfully:

| Test Suite / Scope | Verified Result | Execution Time | Notes |
|---|---|---|---|
| **Durable Pilot Store & Queue Suite** | **14 PASS**, 0 FAIL, 0 ERR | 0.466s | Inbox, Outbox, FSM, Dedup, Crypto, Stop-File |
| **Webhook Secret Installer Suite** | **5 PASS**, 0 FAIL, 0 ERR | <0.001s | Quoting, CRLF, duplicate protection, length |
| **PowerShell Installer Syntax** | **PASS** (`SYNTAX_OK`) | — | AST parse validation on `install_api_co_id_webhook_secret.ps1` |
| **Python Syntax & Compile Check** | **PASS** | — | `py_compile` on `receive_api_co_id_webhook_secret.py`, `activate_api_co_id_pilot.py`, & `disable_api_co_id_pilot.py` |
| **Historical Full Backend Regression** | 872 PASS, 0 FAIL, 222 SKIP | Pre-release | 222 skipped PostgreSQL tests; SQLite production |
| **Historical Linux Deployment Suite** | 232 PASS, 0 FAIL, 0 ERR | Pre-release | Release transaction, atomicity, bytecode exclusion |

---

## 9. Conclusion & Handover Verdict

All technical, infrastructure, and credential preparation requirements for M15.3 are complete:

**Current Verdict:** `M15_3_LIVE_PILOT_READY — ACTIVATION_AWAITING_APPROVAL`  
- Engineering Readiness: **READY**  
- Production Deployment Baseline: **READY**  
- Provider Connectivity: **VERIFIED**  
- Permanent Webhook Registry: **ACTIVE & VERIFIED**  
- Webhook Secret: **INSTALLED & VERIFIED**  
- Activation Tooling: **PREPARED & VERIFIED**  

Antigravity stands ready to execute the atomic activation sequence immediately upon receipt of the consolidated operator authorization.
