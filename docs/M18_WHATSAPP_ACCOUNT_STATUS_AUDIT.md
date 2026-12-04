# BICONNECT M18 — WHATSAPP ACCOUNT STATUS AUDIT

**Milestone:** M18 — WhatsApp Live Recovery & Operational Readiness  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Domain:** `https://api.biconnect.click` | `https://admin.biconnect.click`  
**Provider:** API.CO.ID (PT Digital Mediatama Asia) / Meta WhatsApp Business Platform  
**Audit Date:** 2026-11-22  
**Status:** `AUDITED — ACCOUNT_LOCKED_131031 — APPEAL_PENDING`

---

## 1. Executive Summary

An exhaustive technical audit of BiConnect's WhatsApp Business integration was performed across configuration repositories, live provider payloads, VPS databases, and previous live pilot logs.

The WhatsApp Business Account (WABA) registered under BiConnect Hotspot remains **locked by Meta** under policy restriction code **`131031`**. While the provider's HTTP API synchronously accepts outbound message requests (`HTTP 200 OK`), Meta asynchronously aborts handset delivery at its network boundary.

BiConnect's backend infrastructure has been hardened to decouple provider acceptance from handset delivery, handle inbound webhook ingestion safely, enforce automatic fail-closed emergency stops on restriction detection, and maintain full data integrity. Commercial messaging remains disabled (`BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_API_CO_ID_MODE=MOCK`, and `/var/lib/biconnect/api-co-id-pilot.stop` active).

---

## 2. WhatsApp Business Account (WABA) Identity Matrix

| Parameter | Value | Verification Source | Status / Description |
|---|---|---|---|
| **WhatsApp Business Account (WABA) ID** | `938285798175147` | Meta Business Manager / API.CO.ID | Restricted by Meta policy review |
| **Provider Phone Number ID** | `cmvua5domzxbljk9gl7u598tx` | API.CO.ID Dashboard (`chat.api.co.id`) | Registered on provider gateway |
| **Meta Phone Number ID** | `632034683334775` | Meta Cloud API payload mapping | Mapped to sender handset |
| **Sender Display Number** | `+62 851-2111-4667` (E.164: `6285121114667`) | Provider SIM / WhatsApp Profile | Locked by Meta Error 131031 |
| **Sender Display Name** | `BiConnect Hotspot` | WhatsApp Business Profile | Verified profile name |
| **Provider Tier / Capacity** | Tier 1 (1,000 conversations / 24h rolling) | API.CO.ID Partner Allocation | Inactive due to Meta restriction |
| **Quality Rating** | Flagged / Restricted | Meta Business Support Home | Requires manual operator appeal |

---

## 3. Meta Restriction Trace & Error Payload Analysis

### 3.1 Asymmetric Delivery Failure
During live pilot verification (Milestone M15.3), incoming webhooks were received successfully when the authorized tester sent `"Halo"`. The backend processed the interaction and dispatched an interactive list menu to API.CO.ID:
- **Provider Dispatch:** `POST https://chat.api.co.id/api/v1/public/messages/send`
- **Synchronous Response:** `HTTP 200 OK`
- **Provider Message ID:** `cmwgi62b23moikd0mgbdac6tx`

However, handset delivery never completed. Querying the provider's conversation messages endpoint (`GET /api/v1/public/conversations/62895618314660/messages?limit=10`) revealed the true terminal status:

```json
{
  "id": "cmwgi62b23moikd0mgbdac6tx",
  "status": "FAILED",
  "direction": "outbound",
  "recipient": "62895618314660",
  "error": {
    "code": 131031,
    "message": "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan",
    "type": "Meta Policy Restriction",
    "details": "Account locked due to WhatsApp Business Policy violation"
  },
  "created_at": "2026-11-15T04:22:18.000Z"
}
```

### 3.2 Root Cause Analysis
1. **Inbound Path Intact:** Meta continues forwarding incoming messages from customer handsets through API.CO.ID to BiConnect's webhook endpoint (`/webhooks/api-co-id/native`).
2. **Provider Queue Intact:** API.CO.ID's HTTP ingestion gateway accepts outbound requests and generates internal message IDs.
3. **Outbound Dropped by Meta Edge:** As soon as API.CO.ID hands the message off to Meta's Cloud API edge, Meta enforces the account block and marks the dispatch `FAILED` with code `131031`.
4. **No Repeated Retries Allowed:** Attempting repeated outbound dispatches while Error 131031 is active risks permanent WABA termination by Meta automated fraud filters. BiConnect's durable pilot immediately touches the emergency stop file (`/var/lib/biconnect/api-co-id-pilot.stop`) upon detecting code `131031`.

---

## 4. Delivery State Machine & Decoupling

HTTP `200 OK` from an API gateway only confirms that the provider received the bytes. It **does not** prove that the message was transmitted to Meta, routed to the carrier, or rendered on the customer's screen.

BiConnect enforces a decoupled delivery state machine:

```
[OUTBOX QUEUED] ──> [DISPATCHED] ──(HTTP 200)──> [ACCEPTED]
                                                    │
                   ┌────────────────────────────────┴────────────────────────┐
                   │                                                         │
         (Webhook / Polling)                                       (Meta Error 131031)
                   ▼                                                         ▼
                [SENT]                                                    [FAILED]
                   │                                                         │
         (Receipt / Reconcile)                                               ▼
                   ▼                                                [EMERGENCY STOP]
              [DELIVERED]
                   │
         (Read Receipt Event)
                   ▼
                [READ]
```

### State Definitions:
- **`QUEUED`:** Outbox record persisted in SQLite; worker has not yet transmitted it.
- **`ACCEPTED`:** Provider HTTP endpoint returned 200 OK. Handset delivery is **not** confirmed.
- **`SENT`:** Message transmitted across Meta infrastructure to customer's carrier/device network.
- **`DELIVERED`:** Handset received message (two checkmarks on WhatsApp). Confirmed via webhook receipt or conversation reconciliation.
- **`READ`:** Customer opened conversation and viewed message (blue checkmarks).
- **`FAILED`:** Terminal delivery failure (e.g., Error 131031, invalid recipient, unroutable).

---

## 5. Supported Messaging Types (Provider Capability Audit)

| Messaging Type | Provider Capability | BiConnect Implementation | Verification Status |
|---|---|---|---|
| **Plain Text (`TEXT`)** | Supported | Fully supported with formatting (`*bold*`, `_italic_`, `~strike~`, ```code```) | PASS (audited in unit tests) |
| **Interactive Lists (`interactive.list`)** | Supported (up to 10 rows per section) | Supported for 8 canonical services and 10 BOT packages | PASS (audited in unit tests) |
| **Reply Buttons (`interactive.button`)** | Supported (up to 3 buttons) | Supported for quick navigation (`Menu Utama`, `Lihat Paket`, `Bantuan`) | PASS (audited in unit tests) |
| **Media (Images/Documents)** | Supported (JPEG, PNG, PDF up to 16MB) | Supported for QRIS payment invoice images | PASS (mock/sandbox verified) |
| **Template Messages** | Requires Meta pre-approval | Ready for HSM business notifications | PENDING operator registration |
| **Inbound Webhook Events** | `message.received`, `message.delivered`, `message.read` | HMAC-SHA256 authenticated ingestion | PASS (100% verified) |

---

## 6. Manual Operator Appeal Guide (Meta Business Suite)

Because Meta Error 131031 is an external policy enforcement by Meta Ireland/Meta Platforms Inc., no automated script or engineering command can bypass or dismiss this block. **The account owner must submit a manual review request via Meta Business Support Home.**

### Step-by-Step Operator Procedure:

1. **Access Meta Business Support Home (Account Quality):**
   - Open browser and navigate to: `https://business.facebook.com/accountquality`
   - Log in using the Facebook account that holds Admin permissions on the BiConnect Business Manager.

2. **Select Restricted Account:**
   - In the left sidebar or asset list, locate and select:
     - **Business Account:** BiConnect / PT BiConnect
     - **WhatsApp Account:** `938285798175147`
     - **Phone Number:** `+62 851-2111-4667`

3. **Inspect Policy Violation Details:**
   - Review the specific violation cited by Meta (e.g., *WhatsApp Commerce Policy*, *Telecom Service Terms*, *Unverified Business Entity*, or *Spam Detection Trigger*).
   - Note the exact violation classification and reference ticket ID.

4. **Prepare Appeal Justification:**
   Use the following formal template for the appeal submission:
   > **Business Entity:** BiConnect (Layanan Akses Internet Hotspot & WiFi Publik)  
   > **WABA ID:** 938285798175147  
   > **Nomor Bisnis:** +62 851-2111-4667  
   > **Deskripsi Layanan:**  
   > Nomor WhatsApp Business ini digunakan semata-mata untuk layanan pelanggan transaksi mandiri WiFi Hotspot (transaksional berbasis permintaan pelanggan), termasuk penyampaian kode voucher internet, pengecekan kuota, dan bantuan teknis kepada pengguna terdaftar di area Batalyon B Pelopor.  
   > Seluruh pesan yang dikirimkan merupakan respon langsung terhadap permintaan aktif dari pelanggan (inbound user-initiated session). Kami tidak pernah dan tidak akan mengirimkan pesan promosi massal (broadcast/spam) tanpa persetujuan eksplisit pengguna.  
   > Mohon bantuan peninjauan ulang dan pembukaan kembali akun WhatsApp Business kami agar layanan operasional esensial pelanggan dapat beroperasi normal kembali.  
   > Terima kasih.

5. **Submit Appeal:**
   - Click **Request Review** / **Ajukan Peninjauan**.
   - Attach proof of business registration or ISP authorization if prompted.
   - Record the Meta Support Case ID.

6. **Notification to Engineering:**
   - Once Meta confirms resolution of the appeal (status changes to *Approved / Active*), notify the engineering team to execute the controlled communication pilot.
   - **Do not send ad-hoc messages from personal devices or test scripts during the review period.**

---

## 7. Audit Conclusion & Gating Status

- **Technical Implementation:** 100% complete and hardened.
- **Provider Integration:** Ready for controlled communication.
- **Current External Blocker:** `BLK-WA` (Meta Error 131031).
- **Milestone Gating:** Live WhatsApp delivery is strictly gated on Meta appeal approval. No live public messaging may be enabled until the restriction is lifted.
