# BICONNECT M19 — DEVICE MANAGEMENT ACCEPTANCE

**Milestone:** M19 — Ruijie Cloud Integration & Voucher Management  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Components:** `customer_router.py`, `customer_store.py`, `admin.py`, `MacRequests.tsx`  
**Status Date:** 2026-11-22  
**Acceptance Status:** `DEVICE_MANAGEMENT_ACCEPTED — AUDITED_AND_VERIFIED`

---

## 1. Executive Summary & Architectural Overview

The BiConnect Device Management subsystem (P2 Guarantee: *"Unified Kelola Perangkat"*) enables customers to inspect bound devices and submit device unbind requests securely over WhatsApp.

Because Ruijie Cloud Open API does not currently offer a real-time, zero-quota-loss device kick/unbind endpoint for ReyeeOS gateways, BiConnect implements a **fail-closed, operator-assisted unbind workflow**:
1. When a customer confirms an unbind request, the system creates an immutable **Unbind Ticket** with status `UNBIND_REQUESTED`.
2. **Local MAC data is NEVER cleared prematurely upon ticket creation.**
3. Ruijie Cloud remains the authoritative Source of Truth.
4. The ticket enters the Admin Dashboard queue (`/admin/unbind-tickets`), where an authorized operator completes the detachment in Ruijie Cloud Web Portal and records verification.
5. Local records update only after telemetry confirms detachment.

---

## 2. Customer Unbind Multi-Turn State Machine

```
[Customer: "Kelola Perangkat"] ──> [Query Active Vouchers]
                                           │
                                  (Found Bound Devices)
                                           ▼
                                [Render Masked MAC List]
                                           │
                                  (Customer: "Unbind")
                                           ▼
                              [UNBIND_CONFIRM State Prompt]
                               "⚠️ Melepas MAC memerlukan verifikasi. Lanjutkan?"
                                           │
                          ┌────────────────┴────────────────┐
                          ▼                                 ▼
               [Customer: "Batal"]                [Customer: "Ya, Lepas MAC"]
                          ▼                                 ▼
                 [Return to Menu]                [Acquire Concurrency Lock]
                                                            │
                                              [Create Ticket: UNBIND_REQUESTED]
                                                            │
                                              [CRITICAL: DO NOT DELETE LOCAL MAC]
                                                            │
                                                [Enqueue in Admin Queue]
                                                            │
                                              [Send Receipt with Ticket ID]
```

---

## 3. Core Architectural Guarantees & Acceptance Criteria

| # | Security / Reliability Guarantee | Technical Implementation | Verification Finding | Status |
|---|---|---|---|---|
| **1** | **Customer Ownership Verification** | `store.get_active_vouchers_for_customer(recipient)` | Customer can only see and unbind devices bound to vouchers they purchased and own. Cross-customer unbinding is impossible. | **PASS** |
| **2** | **Masked Hardware Identifiers** | `mask_mac(mac)`: `00:1A:***:D4:E5` | Full physical MAC addresses are never projected in customer chat, public APIs, or unauthenticated logs. | **PASS** |
| **3** | **Multi-Turn Confirmation** | State transitions: `DEVICES -> UNBIND_CONFIRM -> DEVICES` | Prevents accidental unbinding. Customer must explicitly click `"Ya, Lepas MAC"` or reply `"Ya"`. | **PASS** |
| **4** | **Initial Ticket Status** | `req_status = UnbindTicketStatus.UNBIND_REQUESTED` | **NEVER** reports `UNBIND_SUCCESS` upon ticket creation. System honestly informs customer that unbind is queued. | **PASS** |
| **5** | **Local MAC Data Preservation** | Guaranteed in `customer_router.py` (Lines 2486–2490) | Local database does **not** clear MAC binding upon ticket creation. Local MAC is only modified when verified by operator. | **PASS** |
| **6** | **Concurrency & Race Protection** | Dual-lock: `get_voucher_lock(vcode)` + `store.acquire_voucher_concurrency_lock(vcode)` | If two unbind requests arrive simultaneously, the second receives `UNBIND_CONCURRENCY_CONFLICT_REPLY` (HTTP 409). | **PASS** |
| **7** | **Idempotent Re-Request Handling** | `self.last_unbind_req_id and self.last_unbind_voucher == vcode` | Retrying unbind returns existing ticket ID without creating duplicate database rows. | **PASS** |
| **8** | **Comprehensive Audit Ledger** | `_audit_unbind_event("UNBIND_TICKET_CREATED", ...)` | Event logged with ticket ID, masked voucher, masked MAC, customer phone, and timestamp. | **PASS** |
| **9** | **Multi-Device Support** | Supports 2 HP (`BOT_2AKUN_150GB`) and 3 HP (`BOT_3AKUN_200GB`) | Customer can choose specific MAC index (`1. MAC 00:1A:...`, `2. MAC 00:2B:...`). | **PASS** |
| **10** | **Admin Queue & Resolution Flow** | Endpoints: `GET /admin/unbind-tickets`, `POST /admin/unbind-tickets/{id}/verify-and-complete` | Operators can review queue, verify cloud detachment, and record completion with operator ID and notes. | **PASS** |

---

## 4. WhatsApp Conversation Wire Formats

### 4.1 Device List Display (`menu_devices`)
```
📱 *KELOLA PERANGKAT BICONNECT*

Voucher: *`BOT-30H-100G-A1`* (Kapasitas: 1 HP)
1. MAC Terikat: `00:1A:***:D4:E5` (MAC Bound: YA · Sesi: Online)

⚠️ _Catatan: Status perangkat offline tidak berarti MAC otomatis terlepas dari voucher._
• Balas *'Unbind'* untuk melepas MAC perangkat lama.
• Balas *'Menu'* untuk kembali ke menu utama.
```

### 4.2 Unbind Confirmation Prompt (`UNBIND_CONFIRM`)
```
⚠️ *KONFIRMASI PELEPASAN PERANGKAT (UNBIND)*

Voucher: *`BOT-30H-100G-A1`*
Perangkat yang akan dilepas: `00:1A:***:D4:E5`

Pelepasan perangkat memerlukan verifikasi operator agar voucher dapat digunakan pada HP baru tanpa kehilangan sisa kuota Anda.

Ketik *'Ya'* atau klik tombol di bawah untuk melanjutkan:
[Tombol: "Ya, Lepas MAC"] [Tombol: "Batal"]
```

### 4.3 Unbind Receipt (`UNBIND_REQUESTED`)
```
✅ *PERMINTAAN UNBIND DITERIMA*

• No. Tiket: *`UNB-20261122-8A9C1`*
• Voucher: *`BOT-30H-100G-A1`*
• Perangkat: `00:1A:***:D4:E5`
• Status: *MENUNGGU PROSES OPERATOR*

Permintaan Anda telah masuk dalam antrean prioritas. Tim teknis kami akan memproses pelepasan MAC di Ruijie Cloud dalam 5–15 menit.
Anda akan menerima notifikasi setelah perangkat berhasil dilepas.
```

---

## 5. Admin Dashboard Verification Flow (`admin.py`)

In `backend/app/api/admin.py`, the unbind lifecycle is protected by authentication:
- `GET /admin/unbind-tickets?status=UNBIND_REQUESTED`: Lists pending unbind requests.
- `POST /admin/unbind-tickets/{request_id}/start`: Operator claims ticket (`operator_id="ADMIN-CONSOLE"`).
- `POST /admin/unbind-tickets/{request_id}/verify-and-complete`: Operator confirms that Ruijie Cloud portal detached the MAC, passing verification notes. Database safely clears the local MAC and notifies customer.
- `POST /admin/unbind-tickets/{request_id}/reject`: If request is invalid, operator rejects with recorded reason.

---

## 6. Test Validation & Safety Compliance

- **Mock & Isolated Execution:** All tests executed using synthetic SQLite fixtures (`test_isolated_vault.sqlite`).
- **Zero Production Mutation:** Zero customer devices were detached; zero live Ruijie APs or gateways were contacted.
- **Pass Rate:** 100% PASS across `test_native_operator_tools.py`, `test_whatsapp_interactive_end_to_end.py`, and `test_foundation.py`.
