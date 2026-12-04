# BICONNECT — PANDUAN OPERASIONAL RUIJIE OPEN API (OPERATOR RUNBOOK)

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Untuk:** Administrator Sistem & Operator Hotspot BiConnect  
**Tanggal Rilis:** 09 November 2026

---

## 1. Langkah 1: Injeksi Kredensial Resmi Secara Aman

Kredensial resmi telah dikirimkan oleh Kyrie (Ruijie Support) pada email tiket `CS261024-0020` ke alamat `sandimorea953@gmail.com`.

Jalankan perintah berikut di PowerShell untuk memasukkan kredensial tanpa terekam di riwayat shell maupun Git:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\setup_ruijie_credentials.py
```

**Panduan Input:**
1. Masukkan **App ID** dari email Ruijie Support.
2. Masukkan **Secret** (karakter akan disembunyikan saat mengetik).
3. Masukkan **Bootstrap Marker**: Cukup tekan `Enter` (default akan menggunakan `CS261024-0020`).
4. Masukkan **Expected Tenant ID**: Jika belum diketahui, tekan `Enter` untuk auto-discover.

> Skrip akan otomatis menyimpan konfigurasi terenkripsi ke `.private/ruijie_api.env` yang telah dikecualikan dari Git.

---

## 2. Langkah 2: Uji Koneksi & Audit Stok Live

Setelah kredensial tersimpan, jalankan verifikasi live langsung melalui PowerShell:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\audit_ruijie_live_stock.py
```

Skrip ini akan:
1. Melakukan handshake OAuth 2.0 ke `cloud-as.ruijienetworks.com`.
2. Memverifikasi identitas tenant dan kelompok jaringan `8141116`.
3. Membaca seluruh halaman daftar voucher secara read-only.
4. Menghitung jumlah voucher (`UNUSED`, `IN_USE`, `EXPIRED`).
5. Menyimpan snapshot telemetri ke `.private/ruijie_live_stock_audit.json`.

---

## 3. Langkah 3: Pemantauan Stok via WhatsApp Admin

Nomor operator yang terdaftar dalam daftar allowlist admin (`62895618314660`, `6285121114667`, `15556360251`) dapat memantau stok langsung dari percakapan WhatsApp:

| Perintah | Deskripsi | Contoh Output |
| :--- | :--- | :--- |
| `/stok` atau `/stok semua` | Menampilkan tabel stok hybrid lengkap 8 paket. | Menampilkan kolom Paket, Cloud, dan Siap Jual. |
| `/stok 2gb` | Memfilter stok untuk paket 2 GB saja. | Hanya menampilkan baris paket 2 GB. |
| `/ruijie status` | Memeriksa status kesehatan koneksi API dan peringatan sistem. | Menampilkan status koneksi, tenant, dan peringatan aktif. |

---

## 4. Langkah 4: Impor Inventaris Voucher Pra-Cetak (CSV Ruijie)

Untuk menyediakan voucher siap jual (PIN/Password asli) bagi pelanggan yang membayar melalui DOKU:

1. Buka Web Portal Ruijie Reyee Cloud (`https://cloud-as.ruijienetworks.com`).
2. Masuk ke menu **Auth > Voucher > Batch Export (CSV / Excel)**.
3. Simpan file CSV di komputer operator (misal: `vouchers_batch_01.csv`).
4. Jalankan script import berenkripsi AES-256-GCM:
   ```powershell
   powershell -ExecutionPolicy Bypass -File backend\scripts\import_ruijie_vouchers.ps1 -CsvPath "C:\path\to\vouchers_batch_01.csv"
   ```
5. Periksa ketersediaan voucher yang berhasil diimpor:
   ```powershell
   powershell -ExecutionPolicy Bypass -File backend\scripts\check_inventory_masked.ps1
   ```

---

## 5. Panduan Penyelesaian Masalah (Troubleshooting)

- **Masalah: `BLOCKED_AWAITING_LOCAL_CREDENTIALS`**  
  *Penyebab:* File `.private/ruijie_api.env` belum dibuat atau variabel `BICONNECT_RUIJIE_OPEN_API_APP_ID` kosong.  
  *Solusi:* Jalankan kembali `setup_ruijie_credentials.py`.

- **Masalah: `Ruijie Open API: AUTH_REJECTED`**  
  *Penyebab:* Secret atau App ID yang dimasukkan salah, atau akun Ruijie Cloud belum diaktivasi untuk API.  
  *Solusi:* Periksa kembali kesesuaian App ID dan Secret pada email tiket `CS261024-0020`.

- **Masalah: `Ruijie Open API: TENANT_SCOPE_MISMATCH`**  
  *Penyebab:* Nilai `BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID` di `.env` berbeda dengan tenant organisasi asli yang terdaftar di Ruijie Cloud.  
  *Solusi:* Kosongkan sementara baris `BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID` lalu jalankan `audit_ruijie_live_stock.py` untuk melihat tenant ID yang sebenarnya, lalu perbarui nilainya.
