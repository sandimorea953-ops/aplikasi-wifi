# BICONNECT — VOUCHER UNBIND & OPERATOR OPERATIONAL FLOW

**Document ID**: `BICONNECT-DOC-UNBIND-FLOW-01`  
**Date**: 4 November 2026  
**Auditor**: Full-Stack & Network Integration Engineer  
**Status**: VERIFIED & HARDENED IN PRODUCTION CODE  

---

## 1. CUSTOMER JOURNEY (BEARER CREDENTIAL FLOW)

The customer experience is streamlined to 5 intuitive steps without OTP, login, or phone-matching friction:

```
Step 1: Pelanggan membuka "Kelola Perangkat" (menu_devices)
           │
           ▼
Step 2: Memilih "Ganti HP / Lepas MAC" (dev_unbind)
           │
           ▼
Step 3: Memasukkan Kode Voucher (contoh: VC-80GB-ABCD)
        • Validasi Exact Match
        • Validasi Status (Harus ACTIVE)
        • Validasi Masa Aktif (Tidak boleh kadaluwarsa)
        • Validasi MAC (Minimal ada 1 MAC terikat)
        • Proteksi Mode Live: Menolak kode demo dummy (VC-DEMO-*)
        • Durable Rate Limit: Max 5 percobaan salah per 15 menit
           │
           ▼
Step 4: Pemilihan Perangkat (Khusus Voucher Multi-Device 2 HP / 3 HP)
        • Menampilkan MAC termasker (00:1A:***:D4:E5)
        • Pelanggan memilih nomor perangkat yang akan diganti
           │
           ▼
Step 5: Konfirmasi Lepas MAC
        • Peringatan Kredensial Pembawa ditampilkan transparan
        • Tiket diterbitkan: UNB-YYYYMMDD-XXXX (Status: UNBIND_REQUESTED)
        • 🛑 DATA MAC LOKAL TETAP TERIKAT (Zero Premature Mutation)
```

---

## 2. OPERATIONAL STATE MACHINE

| State | Role | Description | MAC Mutation? | Customer WhatsApp Header |
|:---|:---:|:---|:---:|:---|
| `UNBIND_REQUESTED` | Customer | Permintaan dicatat di antrean operator | **TIDAK** | `📋 TIKET PERMINTAAN LEPAS MAC DITERIMA` |
| `UNBIND_PROCESSING` | Operator | Operator sedang membuka console Ruijie | **TIDAK** | Status penanganan aktif di admin |
| `PENDING_VERIFICATION` | System / Ruijie | Telemetri Ruijie masih melaporkan MAC terikat | **TIDAK** | Pesan sukses ditahan, review ulang |
| `COMPLETED_VERIFIED` | Operator / Ruijie | Ruijie mengonfirmasi MAC target terlepas | **YA (Disinkronkan)** | `✅ PELEPASAN MAC BERHASIL DIVERIFIKASI` |
| `REJECTED` | Operator | Permintaan ditolak (fraud, masa aktif habis) | **TIDAK** | Penolakan resmi dengan alasan |

---

## 3. OPERATOR RESOLUTION RUNBOOK

### Skenario: Menindaklanjuti Permintaan Ganti HP Pelanggan
1. **Buka Antrean Tiket**:
   Operator memeriksa tiket aktif via Admin API:
   ```http
   GET /admin/unbind-tickets?status=UNBIND_REQUESTED
   ```
2. **Mulai Penanganan**:
   Operator menandai tiket sedang diproses:
   ```http
   POST /admin/unbind-tickets/{request_id}/start?operator_id=OP-001&notes=Sedang_lepas_di_Ruijie_AP
   ```
3. **Eksekusi Manual pada Ruijie Cloud Web Dashboard**:
   - Login ke `cloud-as.ruijienetworks.com`.
   - Buka Network Group `BiConnect` (Group ID: `8141116`).
   - Buka menu *Authentication ➔ Voucher ➔ Bound Devices*.
   - Temukan kode voucher target dan klik tombol *Unbind / Release MAC*.
4. **Verifikasi dan Penyelesaian**:
   Operator memanggil verifikasi telemetri:
   ```http
   POST /admin/unbind-tickets/{request_id}/verify-and-complete?operator_id=OP-001
   ```
   - Jika Ruijie mengonfirmasi MAC telah hilang, status tiket otomatis berubah menjadi `COMPLETED_VERIFIED` dan database BiConnect melepaskan MAC lokal.
   - Pelanggan kini dapat langsung menghubungkan HP barunya ke WiFi `BiConnect Hotspot` dan login dengan kode voucher.
