# BICONNECT M18 — CONTROLLED WHATSAPP PILOT PLAN

**Milestone:** M18 — WhatsApp Live Recovery & Operational Readiness  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Authorized Tester Phone:** `62895618314660` (Display: `+62 895-6183-14660`)  
**Budget Window:** 30 messages maximum in 24 hours  
**Status:** `STAGED — OPERATOR_AUTHORIZATION_PENDING`

---

## 1. Objective & Operational Scope

The Controlled WhatsApp Pilot is designed to verify real handset rendering, interactive lists, reply buttons, fallback text commands, and delivery state transitions with zero financial risk, zero inventory consumption, and strict isolation.

### Non-Negotiable Safety Boundaries:
1. **Single Tester Only:** The pilot allows exactly one allowlisted phone number (`62895618314660`). Any message from any other sender is immediately ignored without queuing or outbound dispatch.
2. **Strict Message Quota:** Maximum 30 outbound messages total in a rolling 24-hour window. If exceeded, the outbox worker transitions to `BUDGET_EXHAUSTED` and halts.
3. **Zero Financial Transactions:** Payment gateways remain in sandbox/disabled mode. No DOKU payment URLs are generated; no simulated payment bypass is permitted.
4. **Zero Inventory Mutation:** The 40 authentic BOT vouchers in `/var/lib/biconnect/customer_vault.sqlite` remain locked in `AVAILABLE` status. No vouchers are reserved, issued, or assigned.
5. **No Unsolicited Messages:** The bot only replies reactively to explicit user-initiated incoming messages within a 24-hour customer service window.
6. **Instant Emergency Stop:** Touching `/var/lib/biconnect/api-co-id-pilot.stop` immediately suspends all outbound message dispatches across the VPS.

---

## 2. Test Scenarios (WA01 through WA10)

| Scenario ID | Test Name | Tester Input / Trigger | Expected Inbound Payload | Expected Bot Response / Action | Pass Criteria |
|---|---|---|---|---|---|
| **WA01** | **Incoming Greeting** | Handset sends: `"Halo"` or `"Hi"` | Plain text `text.body = "Halo"` | Bot replies with Main Menu interactive list (8 services) | Handset displays interactive menu with button "Pilih Layanan" |
| **WA02** | **Main Menu Response** | Handset clicks "Pilih Layanan" | User views native list sections | 8 options displayed: Beli Voucher, Cek Kuota, Kelola Perangkat, Riwayat, Beli Lagi, Bantuan Admin, Status Jaringan, FAQ | All 8 canonical rows rendered correctly |
| **WA03** | **Interactive List Selection** | Tester selects: `menu_faq` | `interactive.list_reply.id = "menu_faq"` | Bot returns Hotspot FAQ & Troubleshooting Guide with button "Menu Utama" | Clear formatting, quick action buttons rendered |
| **WA04** | **Package Catalog Navigation** | Tester selects: `menu_buy` | `interactive.list_reply.id = "menu_buy"` | Bot returns 10 BOT packages catalog (2GB/8h/5k, 5GB/1d/10k, ..., 80GB/30d/80k, ..., 200GB/30d/200k, all 5 Mbps) | Exactly 10 BOT packages shown with IDR 80,000 for 80 GB |
| **WA05** | **FAQ Response** | Tester sends: `"FAQ"` or `"Panduan"` | Text fallback: `"FAQ"` | Bot returns WiFi connection instructions, login portal URL (`http://10.10.10.1`), and device tips | Accurate guidance delivered; truthful data |
| **WA06** | **Help Response** | Tester sends: `"Bantuan"` | Text fallback: `"Bantuan"` | Bot returns official customer service contact and operational service hours | Official help info displayed |
| **WA07** | **Duplicate Webhook Handling** | Provider sends duplicate WAMID | `id = "<SAME_WAMID>"` | Backend detects duplicate in `inbound_wamid_dedup`, returns `HTTP 200 OK`, suppresses processing | Exactly 1 response sent to handset; no double reply |
| **WA08** | **Delivery Reconciliation** | Worker checks status of outbound message | Outbox job `status = 'ACCEPTED'` | Worker queries `GET /api/v1/public/conversations/{phone}/messages`. Transitions outbox to `DELIVERED` | Outbox record in SQLite moves from `ACCEPTED` to `DELIVERED` |
| **WA09** | **STOP-SALE Purchase Rejection** | Tester attempts to select a package for purchase | `interactive.list_reply.id = "pkg_bot_1hari_5gb"` | Bot returns: *"Mohon maaf, layanan pembelian voucher WiFi saat ini sedang dalam pemeliharaan (STOP-SALE)."* | Zero order created; zero voucher reserved; clean rejection |
| **WA10** | **Emergency Stop Verification** | Operator creates `/var/lib/biconnect/api-co-id-pilot.stop` | Tester sends: `"Halo"` | Webhook returns 200; outbox worker observes stop file, suspends dispatch, logs alert | Zero outbound dispatch; system fail-closed verified |

---

## 3. Detailed Wire Payload Specifications

### 3.1 WA01 — Greeting & Main Menu (Interactive List)
**Outbound Wire Payload (`POST /api/v1/public/messages/send`):**
```json
{
  "recipient_type": "individual",
  "to": "62895618314660",
  "type": "interactive",
  "interactive": {
    "type": "list",
    "header": {
      "type": "text",
      "text": "BiConnect Hotspot Batalyon B"
    },
    "body": {
      "text": "Selamat datang di Layanan Mandiri BiConnect Hotspot.\nSilakan pilih layanan yang Anda butuhkan melalui tombol di bawah:"
    },
    "footer": {
      "text": "BiConnect • Solusi Internet Cepat & Hemat"
    },
    "action": {
      "button": "Pilih Layanan",
      "sections": [
        {
          "title": "Layanan BiConnect",
          "rows": [
            {"id": "menu_buy", "title": "Beli Voucher WiFi", "description": "Katalog 10 paket internet BOT"},
            {"id": "menu_quota", "title": "Cek Kuota & Masa Aktif", "description": "Informasi sisa kuota dan durasi"},
            {"id": "menu_devices", "title": "Kelola Perangkat", "description": "Status HP, MAC, dan ganti perangkat"},
            {"id": "menu_history", "title": "Riwayat Pembelian", "description": "Riwayat transaksi voucher Anda"},
            {"id": "menu_repurchase", "title": "Beli Lagi / Perpanjang", "description": "Beli kembali paket terakhir Anda"},
            {"id": "menu_support", "title": "Bantuan Admin", "description": "Hubungi customer support BiConnect"},
            {"id": "menu_network", "title": "Status Jaringan", "description": "Pantau kestabilan jaringan hotspot"},
            {"id": "menu_faq", "title": "FAQ & Panduan", "description": "Petunjuk penggunaan & FAQ WiFi"}
          ]
        }
      ]
    }
  }
}
```

### 3.2 WA04 — BOT Package Catalog List
**Outbound Wire Payload:**
```json
{
  "recipient_type": "individual",
  "to": "62895618314660",
  "type": "interactive",
  "interactive": {
    "type": "list",
    "header": {
      "type": "text",
      "text": "Katalog Paket Internet BOT"
    },
    "body": {
      "text": "Pilih paket internet hotspot BiConnect sesuai kebutuhan Anda. Seluruh paket berkecepatan 5 Mbps:"
    },
    "footer": {
      "text": "BiConnect Hotspot • Kecepatan 5 Mbps"
    },
    "action": {
      "button": "Pilih Paket",
      "sections": [
        {
          "title": "Paket Harian & Mingguan",
          "rows": [
            {"id": "pkg_bot_8jam_2gb", "title": "2 GB · 8 Jam (Rp5.000)", "description": "1 HP · Kecepatan 5 Mbps"},
            {"id": "pkg_bot_1hari_5gb", "title": "5 GB · 24 Jam (Rp10.000)", "description": "1 HP · Kecepatan 5 Mbps"},
            {"id": "pkg_bot_3hari_15gb", "title": "15 GB · 3 Hari (Rp20.000)", "description": "1 HP · Kecepatan 5 Mbps"},
            {"id": "pkg_bot_7hari_30gb", "title": "30 GB · 7 Hari (Rp30.000)", "description": "1 HP · Kecepatan 5 Mbps"},
            {"id": "pkg_bot_14hari_50gb", "title": "50 GB · 14 Hari (Rp50.000)", "description": "1 HP · Kecepatan 5 Mbps"}
          ]
        },
        {
          "title": "Paket Bulanan (30 Hari)",
          "rows": [
            {"id": "pkg_bot_30hari_80gb", "title": "80 GB · 30 Hari (Rp80.000)", "description": "1 HP · Kecepatan 5 Mbps"},
            {"id": "pkg_bot_30hari_100gb", "title": "100 GB · 30 Hari (Rp100.000)", "description": "1 HP · Kecepatan 5 Mbps"},
            {"id": "pkg_bot_30hari_150gb_1hp", "title": "150 GB · 1 HP (Rp135.000)", "description": "1 HP · 30 Hari · 5 Mbps"},
            {"id": "pkg_bot_2akun_150gb", "title": "150 GB · 2 HP (Rp150.000)", "description": "2 HP · Kuota Bersama · 30 Hari"},
            {"id": "pkg_bot_3akun_200gb", "title": "200 GB · 3 HP (Rp200.000)", "description": "3 HP · Kuota Bersama · 30 Hari"}
          ]
        }
      ]
    }
  }
}
```

---

## 4. Gating Requirements & Execution Prerequisites

The controlled communication pilot **MUST NOT BE LAUNCHED** until all four of the following prerequisites are formally satisfied:

```
[Prereq 1: Meta Appeal Approved] ─────┐
[Prereq 2: Credential Rotated]   ─────┼───> [OPERATOR WRITTEN APPROVAL] ───> [LAUNCH PILOT]
[Prereq 3: Webhook Verified]     ─────┤
[Prereq 4: Emergency Stop Tested] ────┘
```

1. **Meta Restriction Clearance:** Meta Support confirms lifting of policy restriction code `131031` on WABA `938285798175147`.
2. **Credential Rotation Complete:** API.CO.ID API key rotated in accordance with `docs/M18_API_CO_ID_CREDENTIAL_ROTATION_RUNBOOK.md`.
3. **Webhook Readiness:** Permanent webhook `https://api.biconnect.click/webhooks/api-co-id/native` verified and activated in provider portal with valid HMAC secret.
4. **Explicit Operator Approval:** The system operator issues signed authorization specifying the pilot duration and tester phone.
