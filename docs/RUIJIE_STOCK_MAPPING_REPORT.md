# BICONNECT — LAPORAN PEMETAAN STOK VOUCHER & KATALOG DELAPAN PAKET

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Kelompok Jaringan Target:** `8141116` (`BiConnect`)  
**Gateway Target:** `EG310GH-P-E`  
**Sumber Kebenaran Tunggal:** [`backend/app/domain/packages.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py)  
**Tanggal Evaluasi:** 09 November 2026

---

## 1. Matriks Kesesuaian 8 Paket Resmi BiConnect

| No | Kode Paket | Kuota | Durasi | Harga (IDR) | Perangkat | User Group ID Ruijie | Status Integrasi Cloud | Kelayakan Jual |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **1** | `8JAM_2GB` | 2.048 MB (2 GB) | 480 Menit (8 Jam) | Rp6.000 | 1 HP | `430324` | **MAPPED** (Profil Tunggal) | Siap Jual bila stok vault > 0 |
| **2** | `1HARI_5GB` | 5.120 MB (5 GB) | 1.440 Menit (24 Jam) | Rp11.000 | 1 HP | `436676` | **MAPPED** (Profil Tunggal) | Siap Jual bila stok vault > 0 |
| **3** | `3HARI_12GB` | 12.288 MB (12 GB) | 4.320 Menit (3 Hari) | Rp22.000 | 1 HP | `484370` | **MAPPED** (Profil Tunggal) | Siap Jual bila stok vault > 0 |
| **4** | `7HARI_25GB` | 25.600 MB (25 GB) | 10.080 Menit (7 Hari) | Rp40.000 | 1 HP | `430317` | **MAPPED** (Profil Tunggal) | Siap Jual bila stok vault > 0 |
| **5** | `14HARI_50GB` | 51.200 MB (50 GB) | 20.160 Menit (14 Hari) | Rp65.000 | 1 HP | `430316` | **MAPPED** (Profil Tunggal) | Siap Jual bila stok vault > 0 |
| **6** | `30HARI_80GB` | 81.920 MB (80 GB) | 43.200 Menit (30 Hari) | Rp100.000 | 1 HP | `430305` | **MAPPED** (Profil Tunggal) | Siap Jual bila stok vault > 0 |
| **7** | `30HARI_140GB_2HP` | 143.360 MB (140 GB) | 43.200 Menit (30 Hari) | Rp150.000 | 2 HP | `None` | **PROFILE_NOT_AVAILABLE** | **DILARANG JUAL** (`mock_only=True`) |
| **8** | `30HARI_190GB_3HP` | 194.560 MB (190 GB) | 43.200 Menit (30 Hari) | Rp200.000 | 3 HP | `None` | **PROFILE_NOT_AVAILABLE** | **DILARANG JUAL** (`mock_only=True`) |

---

## 2. Analisis Kesenjangan Paket Multi-Perangkat (2 HP & 3 HP)

Paket nomor 7 (`30HARI_140GB_2HP`) dan nomor 8 (`30HARI_190GB_3HP`) memiliki konfigurasi kuota bersama (*shared quota*) untuk multi-device. Pada Ruijie Cloud gateway `EG310GH-P-E`, pembatasan multi-perangkat mengharuskan pembuatan *User Group* khusus dengan atribut `noOfDevice = 2` dan `noOfDevice = 3`.

- **Kondisi Saat Ini:** Administrator jaringan belum membuat kelompok pengguna (User Group) multi-device tersebut di Web Portal Ruijie Cloud.
- **Tindakan Perlindungan Sistem:** Pada codebase BiConnect, kedua paket ini ditandai secara permanen dengan `mock_only=True`. Sistem bot WhatsApp dan alur pembayaran **secara ketat memblokir penerbitan voucher nyata untuk paket ini** sampai User Group ID resmi telah dibuat di portal Ruijie Cloud dan diinjeksikan ke `packages.py`.

---

## 3. Semantik Status Voucher Vendor Ruijie V2.0.3

Pada endpoint `GET /service/api/open/auth/voucher/getList/{groupId}`, Ruijie Cloud mengembalikan kode status numerik sebagai berikut:

| Kode Vendor | Status Normalisasi BiConnect | Makna Teknis Ruijie Cloud | Kebijakan Sistem BiConnect |
| :---: | :--- | :--- | :--- |
| `"1"` | `UNUSED` / `AVAILABLE` | Voucher belum pernah digunakan untuk login captive portal hotspot. | Dihitung sebagai kuota siap pakai di cloud. |
| `"2"` | `IN_USE` / `ACTIVE` | Voucher sedang terikat pada sesi aktif salah satu perangkat di jaringan. | Dihitung sebagai pelanggan sedang aktif. |
| `"3"` | `EXPIRED` | Masa berlaku voucher (durasi atau timestamp kedaluwarsa) telah berakhir. | Dinonaktifkan secara permanen. |
| Lainnya | `UNKNOWN` | Status tidak terdokumentasi atau payload tidak lengkap. | **DILARANG** diperlakukan sebagai stok siap jual. |

---

## 4. Pemisahan Mutlak: CLOUD_STOCK vs SELLABLE_STOCK

Untuk mencegah kerugian pelanggan maupun operator, BiConnect memberlakukan pemisahan ketat:

1. **CLOUD_STOCK (Data Telemetri):**
   - Merupakan jumlah total rekaman voucher yang terbaca dari Ruijie Cloud Open API V2.0.3.
   - Karena API V2.0.3 **TIDAK mengekspos kata sandi captive portal plaintext**, data `CLOUD_STOCK` semata-mata digunakan untuk monitoring kapasitas dan telemetri pemakaian kuota.
2. **SELLABLE_STOCK (Inventaris Lokal Siap Jual):**
   - Merupakan voucher pra-cetak resmi yang diimpor dari file ekspor CSV Portal Ruijie ke dalam database vault lokal.
   - Disimpan menggunakan enkripsi **AES-256-GCM authenticated ciphertext**.
   - Hanya voucher dengan status `AVAILABLE` pada inventaris lokal yang sah untuk dialokasikan saat pembayaran DOKU pelanggan dinyatakan `SUCCESS`.
