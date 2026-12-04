# BICONNECT M32 — CONTROLLED WHATSAPP LIVE PILOT SAFETY PLAN & AUTHORIZATION REQUEST

**Document Identifier:** `BICONNECT_M32_LIVE_PILOT_SAFETY_PLAN.md`  
**Milestone:** `M32 — Phases G, I & J Controlled Live Pilot Safety Design`  
**Live Pilot Execution Status:** **`NOT_EXECUTED`** — **`REQUIRES_OPERATOR_APPROVAL`**

---

## 1. Preservation of Historical M30.4 Forensic Evidence

- **M30.4 Trial Records (`TRIAL-M30-4-001` & `TRIAL-M30-4-002`)** remain **permanently `EXHAUSTED`** in `.private/api-co-id-pilot.stop` (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`) and the SQLite trial ledger.
- **`TRIAL-M30-4-002` Finding Preserved:** Server-accepted second transmission (`3EB01916664B42E3AA36C8`) exceeded the original 1-message limit; it is classified permanently as an **authorization-limit violation**, never as a successful safety proof.
- **Hard Guardrails Enforced in Code ([`config.ts`](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/config.ts), [`store.ts`](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/store.ts), [`server.ts`](file:///C:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/server.ts)):** `TRIAL-M30-4-*` pilot/idempotency reuse is blocked (`429 HISTORICAL_TRIAL_EXHAUSTED`); M32 authorizations require a distinct `pilot_id` row in `pilot_authorizations` with atomic SQLite budget enforcement (`BEGIN IMMEDIATE`), sender/recipient identity checks, expiration check, and fail-closed `FAILED_UNKNOWN` lock on ambiguous transport outcomes.

---

## 2. Outbound Message Budget Calculation for Interactive Live Journey

A 1-message authorization CANNOT complete a live interactive customer conversation initiated from WhatsApp. Exact minimal message budget:

| Step | Customer Action | Outbound System Message Counted in Budget | Running Budget |
|---|---|---|---:|
| 1 | `Halo` | Interactive menu reply (`MENU_REPLY`) | `1` |
| 2 | `Paket` | 10-package BOT catalog (`PACKAGES_REPLY`) | `2` |
| 3 | `BOT_1HARI_5GB` | Selected package detail (`DETAIL_REPLY`) | `3` |
| 4 | `Beli` | Sandbox payment instruction (`BUY_SIMULATION_REPLY` / `WAITING_PAYMENT`) | `4` |
| 5 | *(Authenticated DOKU sandbox callback)* | Outbox mock voucher notification (`VOUCHER_ISSUED`) | `5` |
| 6 | `Status` / `Cek Pesanan` | Final order + voucher verification reply (`ORDER_STATUS_REPLY`) | **`6` max** |

---

## 3. Explicit New Operator Approval Request (Required Before Pairing or Sending)

| Field | Proposed Value / Requirement Requiring Explicit Operator Confirmation |
|---|---|
| **Pilot ID** | New isolated ID `PILOT-M32-STAGE-001` *(never `TRIAL-M30-4-*`)* |
| **Proposed Sender** | `6285899221961` *(historical test handset; revoked sender `62895618314660` & prod `6285121114667` strictly blocked as sender)* |
| **Proposed Recipient** | Operator-designated consenting test handset *(specify `6285121114667` with `BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION=true` OR a non-production consenting tester E.164 — sender and recipient must be distinct)* |
| **Sender Ownership Confirmation** | Operator must explicitly confirm active handset control for pairing & disconnect |
| **Recipient Consent Confirmation** | Operator must explicitly confirm consent of the receiving handset owner |
| **Exact Live Message Count** | **Maximum `6` outbound messages total** (atomic shared ledger across bot replies + voucher delivery) |
| **Exact Permitted Message Types** | `["bot_reply", "voucher_notification"]` *(synthetic orders, sandbox payment, mock voucher only)* |
| **Inbound Replies Authorized** | `true` *(strictly from the allowlisted test recipient DM; media/groups/broadcasts rejected fail-closed)* |
| **Exact Time / Session Scope** | Bounded **15-minute** isolated staging window (`expires_at`), loopback adapter only, `STOP_SALE=true` & `LIVE_WRITES_DISABLED=true` in production |
| **Transport Choice & Policy Risk** | **`EXPERIMENTAL_BAILEYS`** *(explicit disclosure: Baileys is an unofficial reverse-engineered WhatsApp Web client carrying **account restriction/ban risk**; compliant official WhatsApp Business Platform / Meta Cloud API is recommended for commercial rollout)* |
| **Kill-Switch & Rollback Procedure** | Immediate halt via `python backend/scripts/pilot_console.py --emergency-stop "reason"` (writes `.private/api-co-id-pilot.stop`), `POST /v1/control/shutdown`, setting `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`, and unlinking test handset from Linked Devices |
