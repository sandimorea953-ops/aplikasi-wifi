# BICONNECT — LAPORAN AKHIR IMPLEMENTASI & VALIDASI WHATSAPP INTERACTIVE END-TO-END

**Dokumen**: `docs/BICONNECT_INTERACTIVE_WHATSAPP_FINAL_REPORT.md`  
**Tanggal**: 3 November 2026  
**Status**: `READY_FOR_INTERACTIVE_LIVE_TEST` (Pending explicit pilot budget approval)  
**Nomor Bot Resmi**: `+6285121114667`  
**Provider WhatsApp**: API.CO.ID (WABA ID: `938285798175147`, Phone Number ID: `cmvua5domzxbljk9gl7u598tx`)  
**Nomor Penguji Allowlist**: `62895618314660`  

---

## 1. ROOT_CAUSE (Akar Masalah Pengiriman Teks-Only Sebelumnya)

Sebelum perbaikan ini, bot BiConnect selalu membalas pesan masuk dengan teks biasa (*plain text*), bukan pesan interaktif asli WhatsApp (*native list & reply buttons*). Investigasi menemukan 2 akar masalah utama:

1. **Hardcoded Text Dispatch pada Endpoint Webhook**:
   - Di `backend/app/api/api_co_id_webhook.py` (sebelumnya baris 296), payload outbound ke endpoint resmi `POST https://chat.api.co.id/api/v1/public/messages/send` di-hardcode ke:
     ```json
     {
       "channel": "whatsapp",
       "message_type": "text",
       "content": reply_text
     }
     ```
   - Parameter `"message_type": "interactive"` dan dictionary `"interactive"` tidak pernah dikonstruksi atau dikirimkan ke provider API.CO.ID.

2. **Ketiadaan Struktur Wire Interactive pada Router FSM**:
   - `CustomerSessionRouter` di `backend/app/services/customer_router.py` hanya menghasilkan `reply_text` berupa teks markdown tanpa membangun dictionary WhatsApp Interactive resmi (`type: "list"` atau `type: "button"`).
   - Akibatnya, webhook tidak memiliki payload terstruktur untuk diteruskan ke provider.

---

## 2. MODIFIED_FILES (Berkas yang Diperbarui)

| File | Komponen | Perubahan Kunci |
|---|---|---|
| `backend/app/domain/interactive_messages.py` | Kontrak Wire Pydantic | Fleksibilitas parameter `list_message` & `buttons_message` tanpa truncation/slicing implisit agar validasi Pydantic berjalan tegas. |
| `backend/app/services/customer_router.py` | FSM & Interactive Renderer | Definisi `MAIN_MENU_ROWS` (8 layanan resmi), generator interaktif untuk Menu Utama (`type: "list"`), Katalog 8 Paket (`type: "list"`), Detail Paket (`type: "button"`), Konfirmasi Pembelian (`type: "button"`), dan Voucher Demo (`type: "button"`). Integrasi `_ensure_demo_voucher()`. |
| `backend/scripts/biconnect_uat.py` | UAT Runner | Re-export `CustomerSessionRouter` dari `app.services.customer_router` guna konsistensi single source of truth. |
| `backend/app/api/api_co_id_webhook.py` | Inbound Parser & Outbound Dispatcher | Parsing `list_reply`, `button_reply`, dan `context.id`. Dispatch native interactive payload. Controlled fallback ke text jika HTTP error non-200. Enforce single outbound delivery (tanpa double reply). |
| `backend/app/main.py` | ASGI App Composition | Pemisahan rute webhook dari sub-app `bot_app` dan penyembunyian schema internal (`include_in_schema=False`) demi isolasi OpenAPI. |
| `backend/tests/test_whatsapp_interactive_end_to_end.py` | QA Test Suite | 12 tes komprehensif menguji seluruh spesifikasi list, buttons, batas karakter, FSM, recovery, fallback, dan deduplikasi outbound. |
| `scratch/run_test_suite.py` | Regression Test Suite | Runner terintegrasi 79 unit tests (100% PASS). |

---

## 3. INTERACTIVE_RENDERER_STATUS

Seluruh fase navigasi FSM BiConnect kini dilengkapi renderer pesan interaktif WhatsApp yang lolos validasi `WIRE` Pydantic:

- **Menu Utama** (`MENU`):
  - Tipe: Native WhatsApp List (`type: "list"`).
  - Header: `"BiConnect WiFi"` (14 karakter ≤ 60).
  - Body: Sambutan dan instruksi pemilihan layanan (≤ 1024 karakter).
  - Button CTA: `"Lihat Menu"` (10 karakter ≤ 20).
  - Section: `"Layanan BiConnect"` (17 karakter ≤ 24).
  - Total Rows: Tepat 8 baris layanan (≤ 10 baris limit WhatsApp).

- **Katalog Paket** (`CATALOG`):
  - Tipe: Native WhatsApp List (`type: "list"`).
  - Header: `"Katalog Paket Internet"` (22 karakter ≤ 60).
  - Button CTA: `"Pilih Paket"` (11 karakter ≤ 20).
  - Section: `"Daftar Paket Resmi"` (18 karakter ≤ 24).
  - Rows: 8 paket terurut ascending berdasarkan kuota (2 GB s/d 190 GB).

- **Rincian Paket** (`PACKAGE_DETAIL`):
  - Tipe: Native WhatsApp Quick Reply Buttons (`type: "button"`).
  - Body: Rincian kuota, masa aktif, batas perangkat, harga IDR.
  - Buttons (3 tombol ≤ 3 limit WhatsApp):
    1. `btn_buy_now` -> `"Beli Sekarang"` (13 karakter ≤ 20)
    2. `btn_other_pkg` -> `"Pilih Paket Lain"` (16 karakter ≤ 20)
    3. `btn_main_menu` -> `"Menu Utama"` (10 karakter ≤ 20)

- **Simulasi Konfirmasi Pembelian** (`PURCHASE`):
  - Tipe: Native WhatsApp Quick Reply Buttons (`type: "button"`).
  - Body: Rincian paket, Order ID, DOKU Sandbox payment info.
  - Buttons (3 tombol):
    1. `btn_confirm_pay` -> `"Konfirmasi"` (10 karakter ≤ 20)
    2. `btn_change_pkg` -> `"Ubah Paket"` (10 karakter ≤ 20)
    3. `btn_cancel` -> `"Batalkan"` (8 karakter ≤ 20)

- **Pembayaran Berhasil & Voucher Demo** (`PAYMENT_MOCK`):
  - Tipe: Native WhatsApp Quick Reply Buttons (`type: "button"`).
  - Body: Kode voucher demo, masa berlaku, panduan login SSID hotspot.
  - Buttons (3 tombol):
    1. `btn_quota` -> `"Cek Kuota"` (9 karakter ≤ 20)
    2. `btn_buy_more` -> `"Beli Paket Lain"` (15 karakter ≤ 20)
    3. `btn_main_menu` -> `"Menu Utama"` (10 karakter ≤ 20)

---

## 4. OUTBOUND_PAYLOAD_VALIDATION

Kontrak resmi API.CO.ID dipenuhi secara presisi:
- **Endpoint**: `POST https://chat.api.co.id/api/v1/public/messages/send`
- **Headers**:
  - `Authorization: Bearer <API_KEY>`
  - `Content-Type: application/json`
- **Wire Payload Structure**:
  ```json
  {
    "phone_number": "62895618314660",
    "channel": "whatsapp",
    "message_type": "interactive",
    "whatsapp_phone_number_id": "cmvua5domzxbljk9gl7u598tx",
    "interactive": {
      "type": "list",
      "header": { "type": "text", "text": "BiConnect WiFi" },
      "body": { "text": "Selamat datang di BiConnect! Pilih layanan yang ingin digunakan." },
      "action": {
        "button": "Lihat Menu",
        "sections": [
          {
            "title": "Layanan BiConnect",
            "rows": [
              { "id": "menu_buy", "title": "Beli Voucher WiFi", "description": "Katalog 8 paket internet hemat" },
              { "id": "menu_quota", "title": "Cek Kuota & Status", "description": "Periksa sisa kuota dan masa aktif" },
              { "id": "menu_devices", "title": "Perangkat Terhubung", "description": "Info MAC dan batas perangkat HP" },
              { "id": "menu_unbind", "title": "Permintaan Unbind MAC", "description": "Permintaan pelepasan MAC perangkat" },
              { "id": "menu_history", "title": "Riwayat Transaksi", "description": "Riwayat pembelian voucher Anda" },
              { "id": "menu_support", "title": "Bantuan Admin", "description": "Hubungi customer support BiConnect" },
              { "id": "menu_network", "title": "Status Jaringan", "description": "Pantau kestabilan jaringan hotspot" },
              { "id": "menu_faq", "title": "FAQ & Panduan", "description": "Petunjuk penggunaan & FAQ WiFi" }
            ]
          }
        ]
      }
    }
  }
  ```

---

## 5. INBOUND_PARSER_STATUS

Parser pada `backend/app/api/api_co_id_webhook.py` secara tangguh mengekstraksi balasan pelanggan dari dua format amplop (Meta raw envelope maupun flat envelope API.CO.ID):
1. **Interactive List Reply**:
   - `raw.interactive.list_reply.id` atau `data.list_reply.id` -> dipetakan ke `selected_id`.
   - `raw.interactive.list_reply.title` atau `data.list_reply.title` -> dipetakan ke `raw_text`.
2. **Interactive Button Reply**:
   - `raw.interactive.button_reply.id` atau `data.button_reply.id` -> dipetakan ke `selected_id`.
   - `raw.interactive.button_reply.title` atau `data.button_reply.title` -> dipetakan ke `raw_text`.
3. **Context Tracing**:
   - `raw.context.id` atau `data.context_id` diekstrak untuk melacak pesan induk yang dibalas pengguna dan dicatat dalam audit trail `api_co_id_live_audit.jsonl`.
4. **FSM Routing**:
   - `CustomerSessionRouter.process_input(text, selected_id)` langsung menerima `selected_id` (misal: `"menu_buy"`, `"pkg_1hari_5gb"`, `"btn_confirm_pay"`), mentransisikan state secara deterministik tanpa bergantung pada kecocokan teks bebas.

---

## 6. MAIN_MENU_LIST_STATUS

| Parameter WhatsApp | Batas Maksimum | Nilai Aktual BiConnect | Status |
|---|---|---|---|
| Header Text | 60 karakter | `"BiConnect WiFi"` (14 karakter) | **PASS** |
| Body Text | 1024 karakter | 65 karakter | **PASS** |
| Button Label | 20 karakter | `"Lihat Menu"` (10 karakter) | **PASS** |
| Section Title | 24 karakter | `"Layanan BiConnect"` (17 karakter) | **PASS** |
| Jumlah Rows | 10 baris | 8 baris | **PASS** |
| Row Title | 24 karakter | Maksimum 21 karakter (`"Permintaan Unbind MAC"`) | **PASS** |
| Row Description | 72 karakter | Maksimum 35 karakter | **PASS** |
| Keunikan Row ID | Unik | 8 ID unik (`menu_*`) | **PASS** |

---

## 7. PACKAGE_LIST_STATUS

Semua 8 paket internet terdaftar dengan harga dan spesifikasi resmi:

| No | Row ID | Row Title (≤ 24) | Row Description (≤ 72) | Quota | Masa Aktif | Harga |
|---|---|---|---|---|---|---|
| 1 | `pkg_8jam_2gb` | `"2 GB / 8 Jam"` | `"Rp6.000 · 1 HP · 5 Mbps"` | 2 GB | 8 Jam | Rp6.000 |
| 2 | `pkg_1hari_5gb` | `"5 GB / 1 Hari"` | `"Rp11.000 · 1 HP · 5 Mbps"` | 5 GB | 1 Hari | Rp11.000 |
| 3 | `pkg_3hari_12gb` | `"12 GB / 3 Hari"` | `"Rp22.000 · 1 HP · 5 Mbps"` | 12 GB | 3 Hari | Rp22.000 |
| 4 | `pkg_7hari_25gb` | `"25 GB / 7 Hari"` | `"Rp40.000 · 1 HP · 5 Mbps"` | 25 GB | 7 Hari | Rp40.000 |
| 5 | `pkg_14hari_50gb` | `"50 GB / 14 Hari"` | `"Rp65.000 · 1 HP · 5 Mbps"` | 50 GB | 14 Hari | Rp65.000 |
| 6 | `pkg_30hari_80gb` | `"80 GB / 30 Hari"` | `"Rp100.000 · 1 HP · 5 Mbps"` | 80 GB | 30 Hari | Rp100.000 |
| 7 | `pkg_30hari_140gb_2hp` | `"140 GB / 30 Hari (2 HP)"` | `"Rp150.000 · Kuota Bersama 2 HP"` | 140 GB | 30 Hari | Rp150.000 |
| 8 | `pkg_30hari_190gb_3hp` | `"190 GB / 30 Hari (3 HP)"` | `"Rp200.000 · Kuota Bersama 3 HP"` | 190 GB | 30 Hari | Rp200.000 |

*Catatan: Seluruh Row Title (maks 23 karakter) dan Description (maks 32 karakter) mematuhi batas ketat WhatsApp.*

---

## 8. REPLY_BUTTON_STATUS

| Tampilan | Button 1 (ID & Label) | Button 2 (ID & Label) | Button 3 (ID & Label) | Status |
|---|---|---|---|---|
| **Detail Paket** | `btn_buy_now`: `"Beli Sekarang"` (13) | `btn_other_pkg`: `"Pilih Paket Lain"` (16) | `btn_main_menu`: `"Menu Utama"` (10) | **PASS** |
| **Konfirmasi Beli** | `btn_confirm_pay`: `"Konfirmasi"` (10) | `btn_change_pkg`: `"Ubah Paket"` (10) | `btn_cancel`: `"Batalkan"` (8) | **PASS** |
| **Voucher Demo** | `btn_quota`: `"Cek Kuota"` (9) | `btn_buy_more`: `"Beli Paket Lain"` (15) | `btn_main_menu`: `"Menu Utama"` (10) | **PASS** |

*Semua judul tombol memiliki panjang ≤ 20 karakter dan jumlah tombol per pesan tepat 3 (≤ 3).*

---

## 9. TEXT_FALLBACK_STATUS

- **Fallback Otomatis saat HTTP Error**:
  - Jika pengiriman native interactive gagal (misal response API.CO.ID `400 Bad Request` karena device pengguna tidak mendukung interactive message), sistem secara instan mengirimkan pesan cadangan berbasis teks (`message_type: "text"`).
  - Tercatat di log audit dengan status: `"OUTBOUND_TEXT_FALLBACK_SENT"`.
- **Kompatibilitas Klien Non-Interaktif**:
  - Pelanggan yang membalas menggunakan angka biasa (misal mengetik `"1"`, `"2"`) atau kata kunci teks (`"Beli"`, `"Menu"`, `"Kembali"`) tetap diproses dengan mulus oleh router FSM.
- **Pencegahan Double-Reply**:
  - Jika pengiriman native interactive berhasil (`status_code == 200`), pengiriman teks cadangan ditiadakan. Pelanggan dijamin hanya menerima **1 pesan balasan tunggal**.

---

## 10. UNIT_TEST_RESULTS

Hasil pengujian `backend/tests/test_whatsapp_interactive_end_to_end.py`:

```
test_01_main_menu_interactive_list_payload           ... PASS
test_02_packages_interactive_list_payload            ... PASS
test_03_package_detail_reply_buttons_payload         ... PASS
test_04_purchase_confirmation_reply_buttons_payload  ... PASS
test_05_whatsapp_character_length_limits             ... PASS
test_06_inbound_list_reply_parsing                   ... PASS
test_07_inbound_button_reply_parsing                 ... PASS
test_08_fsm_complete_journey_transitions             ... PASS
test_09_stale_clicks_and_session_recovery            ... PASS
test_10_provider_http_error_triggers_text_fallback   ... PASS
test_11_single_outbound_no_double_reply              ... PASS
test_12_text_fallback_compatibility                 ... PASS

----------------------------------------------------------------------
Ran 12 tests in 0.596s
OK (12/12 PASS - 100%)
```

Hasil pengujian regresi menyeluruh (`scratch/run_test_suite.py`):
```
Ran 79 tests in 1.491s
OK (TOTAL TESTS: 79, FAILURES: 0, ERRORS: 0)
```

---

## 11. LIVE_TEST_STATUS

- Status: `READY_FOR_INTERACTIVE_LIVE_TEST`
- Sistem backend port `8792` dan Cloudflare Tunnel HTTPS (`https://affiliate-understand-humor-example.trycloudflare.com`) aktif.
- Webhook Ingress URL: `https://affiliate-understand-humor-example.trycloudflare.com/webhooks/api-co-id/native`.
- Webhook API.CO.ID ID `cmvxo1zx2t39jjk9geiifegm2` (`BiConnect-Native-Interactive`) di CRM disinkronkan ke URL tunnel aktif.
- Kuota outbound aman (`max_pilot_outbound = 3` diterapkan ketat).
- DOKU Sandbox & Ruijie Read-Only / Mock tetap aktif.
- **Tindakan selanjutnya**: Menunggu persetujuan eksplisit pemilik (Owner Approval) untuk mengirimkan pesan uji coba nyata (Halo / Tombol Interaktif) ke nomor WhatsApp `+6285121114667`.

---

## 12. REMAINING_BLOCKERS

- **Kode & Kontrak**: Tidak ada blocker (Zero Blockers).
- **Infrastruktur**: Siap beroperasi.
- **Otorisasi**: Memerlukan persetujuan pengguna untuk menggunakan kuota pesan live outbound WhatsApp nyata.
