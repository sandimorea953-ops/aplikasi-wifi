# BICONNECT — CUSTOMER JOURNEY & CONVERSATIONAL COMMERCE SPECIFICATION
## Comprehensive End-to-End Customer Experience across 10 Canonical BOT Packages

**Document ID:** `DOC-BICONNECT-CUSTOMER-JOURNEY-01`  
**Milestone:** M26 Master Final Execution  
**Date:** 2026-11-24  
**Status:** `VERIFIED_E2E_CANONICAL`  
**Primary Channel:** WhatsApp Business (via API.CO.ID Cloud API / Embedded Sign-up)  
**Simulator Interface:** `http://127.0.0.1:4175/#whatsapp_simulator`  

---

## 1. Overview & Architecture

BiConnect provides an autonomous, voucher-first hotspot WiFi commerce and customer service experience powered entirely by natural Indonesian conversational messaging via WhatsApp. 

### Core Principles:
1. **Zero Registration Barrier:** Customers never register accounts or create usernames/passwords. Identity is anchored strictly to their verified WhatsApp E.164 phone number.
2. **Provider-Agnostic Engine:** The core `CustomerSessionRouter` operates on abstract domain contracts (`CustomerInboundMessage` $\rightarrow$ `CustomerOutboundMessage`), supporting API.CO.ID, Meta Cloud API, and local browser simulator wire formats identically.
3. **Conversational State Machine:** Transitions cleanly through deterministically guarded states: `MENU`, `CATALOG`, `PACKAGE_DETAIL`, `WAITING_PAYMENT`, `PURCHASE`, `PAYMENT_CONFIRMED`, `QUOTA`, `DEVICES`, `UNBIND`, `UNBIND_SELECT_DEVICE`, `UNBIND_CONFIRM`, `HISTORY`, `REPURCHASE`, and `SUPPORT`.
4. **Strict PII Protection:** Phone numbers, MAC addresses, and voucher codes are masked across all UI screens, logs, and external audit traces.

---

## 2. Canonical 10 BOT Packages Catalog

| No. | Package Code | Display Name | Price (IDR) | Quota | Duration | Devices | Speed | Profile ID |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `BOT_8JAM_2GB` | 2 GB · 8 Jam | Rp 5.000 | 2.048 MB | 8 Jam (480 min) | 1 HP | 5 Mbps | `32950535561131570729195171460393` |
| 2 | `BOT_1HARI_5GB` | 5 GB · 24 Jam | Rp 10.000 | 5.120 MB | 24 Jam (1.440 min) | 1 HP | 5 Mbps | `96141211864576049075804115818652` |
| 3 | `BOT_3HARI_15GB` | 15 GB · 3 Hari | Rp 20.000 | 15.360 MB | 3 Hari (4.320 min) | 1 HP | 5 Mbps | `08192626599380983348880610812841` |
| 4 | `BOT_7HARI_30GB` | 30 GB · 7 Hari | Rp 30.000 | 30.720 MB | 7 Hari (10.080 min) | 1 HP | 5 Mbps | `45472609227312587331892947510437` |
| 5 | `BOT_14HARI_50GB` | 50 GB · 14 Hari | Rp 50.000 | 51.200 MB | 14 Hari (20.160 min) | 1 HP | 5 Mbps | `07247026058832460718608003352989` |
| 6 | `BOT_30HARI_80GB` | 80 GB · 30 Hari | Rp 80.000 | 81.920 MB | 30 Hari (43.200 min) | 1 HP | 5 Mbps | `40303967522470421851970081290112` |
| 7 | `BOT_30HARI_100GB` | 100 GB · 30 Hari | Rp 100.000 | 102.400 MB | 30 Hari (43.200 min) | 1 HP | 5 Mbps | `35474051005060156522593662159232` |
| 8 | `BOT_30HARI_150GB_1HP`| 150 GB · 1 HP · 30 Hari | Rp 135.000 | 153.600 MB | 30 Hari (43.200 min) | 1 HP | 5 Mbps | `60513786496415563070459272184092` |
| 9 | `BOT_2AKUN_150GB` | 150 GB · 2 HP · 30 Hari | Rp 150.000 | 153.600 MB | 30 Hari (43.200 min) | 2 HP | 5 Mbps | `99959192905946466810623180274796` |
| 10 | `BOT_3AKUN_200GB` | 200 GB · 3 HP · 30 Hari | Rp 200.000 | 204.800 MB | 30 Hari (43.200 min) | 3 HP | 5 Mbps | `93226783096281228828121093287546` |

---

## 3. Conversational Journey States & Indonesian Message Templates

### 1. Menu Utama (`MENU_REPLY` / State: `MENU`)
Customer greets bot with *"halo"*, *"menu"*, or *"mulai"*:
```
🌐 *Menu Utama Layanan WiFi BiConnect* — LAYANAN RESMI BICONNECT WIFI
Nomor Anda: *628***4660*

Pilih layanan yang Anda butuhkan:
1. 🛒 *Beli Voucher WiFi*
2. 📊 *Cek Kuota & Masa Aktif*
3. 📱 *Kelola Perangkat (MAC / Ganti HP)*
4. 📜 *Riwayat Pembelian*
5. 🔄 *Beli Lagi / Perpanjang*
6. 📞 *Bantuan Admin*
7. 📶 *Status Jaringan*
8. ❓ *FAQ & Panduan*

💡 _Ketik angka *1*-*8* atau pilih dari menu interaktif WhatsApp._
```

### 2. Katalog Paket (`PACKAGES_REPLY` / State: `CATALOG`)
Customer selects *"1"* or clicks *"Beli Voucher WiFi"*:
```
📦 *Katalog 10 Paket Internet BiConnect:*

1. *2 GB / 8 Jam* (BOT_8JAM_2GB) — Rp5.000
2. *5 GB / 1 Hari* (BOT_1HARI_5GB) — Rp10.000
3. *15 GB / 3 Hari* (BOT_3HARI_15GB) — Rp20.000
4. *30 GB / 7 Hari* (BOT_7HARI_30GB) — Rp30.000
5. *50 GB / 14 Hari* (BOT_14HARI_50GB) — Rp50.000
6. *80 GB / 30 Hari* (BOT_30HARI_80GB) — Rp80.000
7. *100 GB / 30 Hari* (BOT_30HARI_100GB) — Rp100.000
8. *150 GB / 30 Hari* (BOT_30HARI_150GB_1HP) — Rp135.000
9. *150 GB / 30 Hari (2 HP)* (BOT_2AKUN_150GB) — Rp150.000
10. *200 GB / 30 Hari (3 HP)* (BOT_3AKUN_200GB) — Rp200.000

• Balas angka *1* s/d *10* untuk rincian paket.
• Balas *'Menu'* untuk kembali ke menu utama.
```

### 3. Rincian Paket (`DETAIL_REPLY` / State: `PACKAGE_DETAIL`)
Customer selects a package, e.g. *"2"* or clicks row *"BOT_1HARI_5GB"*:
```
📋 *Rincian Paket Internet BiConnect*

• Paket: *5 GB · 24 Jam* (BOT_1HARI_5GB)
• Total Kuota: *5 GB (5.120 MB)*
• Masa Aktif: *24 Jam*
• Kecepatan: *Hingga 5 Mbps*
• Maksimal Perangkat: *1 HP*
• Harga Resmi: *Rp10.000*

_Kecepatan stabil tanpa buffering, cocok untuk streaming & browsing seharian._

💡 Balas *'1'* atau klik tombol di bawah untuk lanjut beli.
```

### 4. Konfirmasi Pesanan & Instruksi Bayar (`BUY_SIMULATION_REPLY` / State: `PURCHASE`)
Customer clicks *"Beli Sekarang"* or replies *"1"*:
```
🛒 *KONFIRMASI PESANAN VOUCHER* (SIMULASI PEMBELIAN VOUCHER)

• Order ID: *`ORD-SIM-20261124-7CD94E`*
• Paket: *5 GB / 1 Hari*
• Batas HP: *1 Perangkat*
• Total Bayar: *Rp10.000*
• Gateway: *DOKU Sandbox (QRIS)*
• Status: *Menunggu Pembayaran (UNPAID)*

• Balas *'Bayar'* untuk menyelesaikan pembayaran via QRIS.
• Balas *'Ubah'* untuk memilih paket lain.
• Balas *'Batal'* untuk membatalkan.
```

### 5. Pengiriman Voucher Resmi (`PAYMENT_CONFIRMED_REPLY` / State: `PAYMENT_CONFIRMED`)
Payment settlement detected via DOKU webhook or operator simulation:
```
🎉 *PEMBAYARAN BERHASIL — VOUCHER RESMI AKTIF*

Terima kasih! Pembayaran pesanan *`ORD-SIM-20261124-7CD94E`* telah diverifikasi lunas.

🔑 *KODE VOUCHER ANDA:*
*`VC-5GB-A1B2`*
_(Simpan kode ini dengan aman)_

📋 *RINCIAN PAKET:*
• Paket: *5 GB / 1 Hari* (BOT_1HARI_5GB)
• Total Kuota: *5.00 GB*
• Masa Berlaku: *24 Jam sejak login pertama*
• Batas Perangkat: *1 HP*

📱 *PANDUAN LOGIN HOTSPOT:*
1. Hubungkan HP ke WiFi: *BiConnect-Hotspot*
2. Buka browser, kunjungi: *http://192.168.110.1:8080*
3. Masukkan Kode Voucher: *`VC-5GB-A1B2`*
4. Klik tombol *LOGIN* dan selamat menikmati internet cepat!

💡 _Ketik *'Cek Kuota'* untuk memantau sisa kuota atau *'Menu'* untuk kembali._
```

### 6. Pembelian Perpanjangan Terantre (`RENEWAL_QUEUED`)
Customer purchases while an active voucher is already running:
```
🔄 *PEMBAYARAN BERHASIL — PERPANJANGAN DIANTREKAN*

Pembayaran perpanjangan *`ORD-SIM-20261124-9BC10D`* berhasil diverifikasi!

Karena Anda masih memiliki voucher aktif (*`VC-5GB-A1B2`*), paket baru ini telah *diantrekan dengan aman*:

• Kode Voucher Baru: *`VC-7GB-C3D4`*
• Paket Antrean: *30 GB / 7 Hari* (BOT_7HARI_30GB)
• ID Antrean: *`RNW-8A14E012`*
• Status: *TERJADWAL OTOMATIS*

🛡️ *Ketentuan Antrean:*
1. Kuota dan masa aktif paket saat ini tetap berjalan normal hingga habis/kedaluwarsa.
2. Paket antrean akan *otomatis aktif* segera setelah paket sebelumnya selesai.
3. Anda tidak perlu memasukkan kode baru; sistem menyambungkan akses secara otomatis.
```

### 7. Cek Kuota & Masa Aktif (`QUOTA_REPLY` / State: `QUOTA`)
Customer texts *"cek kuota"*:
```
📊 *CEK KUOTA & MASA AKTIF VOUCHER*

• Kode Voucher: *`VC-5GB-A1B2`*
• Paket: *5 GB* (BOT_1HARI_5GB)
• Sisa Kuota: *4.10 GB* / 5 GB
• Masa Berlaku: *s/d 25-11-2026 12:30 WIB*
• Status: *AKTIF*
• Perangkat Terikat: *1/1 HP (BC:A1:***:D4:E5)*

Balas *'Menu'* untuk kembali ke menu utama.
```

### 8. Kelola Perangkat & Pelepasan MAC (`DEVICES_REPLY` / `UNBIND_REPLY`)
Customer texts *"kelola perangkat"*:
```
📱 *STATUS PERANGKAT TERHUBUNG*

Kode Voucher: *`VC-MULTI-BOT2AK`*
Batas Maksimal: *2 HP*
Status: *2/2 HP Terhubung*

Daftar Perangkat:
1. MAC: *`BC:A1:***:D4:E5`* (Online)
2. MAC: *`00:1A:***:4D:5E`* (Online)

💡 Ingin memindahkan voucher ke HP lain?
Balas *'Lepas'* atau klik tombol *Reset Perangkat* di bawah.
```

Upon selecting device 1:
```
⚠️ *KONFIRMASI RESET PERANGKAT*

Apakah Anda yakin ingin melepas perangkat:
• MAC: *`BC:A1:***:D4:E5`*
• Dari Voucher: *`VC-MULTI-BOT2AK`*?

Setelah dilepas, Anda dapat menghubungkan HP baru menggunakan kode voucher yang sama.

Balas *'YA'* untuk konfirmasi atau *'BATAL'* untuk membatalkan.
```

Upon confirmation:
```
✅ *PERANGKAT BERHASIL DI-RESET*

Perangkat *`BC:A1:***:D4:E5`* telah diverifikasi lepas dari voucher *`VC-MULTI-BOT2AK`*.
Sisa perangkat terikat: *1/2 HP*.

Anda sekarang dapat login menggunakan HP baru di portal hotspot BiConnect.
```

### 9. Riwayat Transaksi (`HISTORY_REPLY` / State: `HISTORY`)
Customer texts *"riwayat"*:
```
📜 *RIWAYAT TRANSAKSI VOUCHER*

1. *ORD-SIM-20261124-7CD94E* [SANDBOX] · 5 GB / 1 Hari · Rp10.000 (LUNAS)
2. *ORD-SIM-20261123-11A89B* [SANDBOX] · 2 GB / 8 Jam · Rp5.000 (LUNAS)

Balas *'Menu'* untuk kembali.
```

### 10. Pengingat Otomatis Proaktif (Proactive Push Reminders)
- **Kuota Menipis (<20%):**
  ```
  ⚠️ *PENGINGAT: SISA KUOTA MENIPIS*
  
  Sisa kuota voucher *`VC-5GB-****`* Anda tersisa *800 MB*.
  Agar internet Anda tidak terputus, Anda dapat memperpanjang paket sekarang.
  
  Balas *'Beli'* untuk melihat paket perpanjangan.
  ```
- **Masa Aktif Hampir Habis (<12 Jam):**
  ```
  ⏳ *PENGINGAT: MASA AKTIF HAMPIR HABIS*
  
  Masa aktif voucher *`VC-5GB-****`* Anda akan berakhir pada *25-11-2026 12:30 WIB*.
  Segera perpanjang agar tetap terhubung.
  ```
- **Voucher Kedaluwarsa:**
  ```
  ❌ *VOUCHER KEDALUWARSA*
  
  Voucher *`VC-5GB-****`* Anda telah kedaluwarsa. Terima kasih telah menggunakan layanan BiConnect Hotspot.
  
  Balas *'Menu'* untuk membeli voucher baru.
  ```
- **Paket Antrean Diaktifkan:**
  ```
  ✨ *PAKET ANTREAN ANDA KINI AKTIF!*
  
  Voucher perpanjangan *`VC-7GB-****`* (Paket 30 GB / 7 Hari) telah otomatis aktif.
  Masa berlaku baru Anda s/d *02-12-2026 12:30 WIB*. Selamat menikmati internet cepat!
  ```

---

## 4. Emergency Stop-Sale Protection

When `BICONNECT_STOP_SALE_ENABLED=true` is enforced by the operator:
```
⚠️ *PENJUALAN DIHENTIKAN SEMENTARA (STOP-SALE AKTIF)*

Pembelian voucher baru sedang ditutup sementara oleh admin untuk pemeliharaan.
Pelanggan yang sudah membeli tetap dapat mengecek kuota, riwayat, atau meminta bantuan.

Ketik *menu* untuk kembali ke menu utama.
```
All existing vouchers, quota lookups, MAC resets, and support flows remain operational, ensuring fail-closed safety without service disruption to existing active users.
