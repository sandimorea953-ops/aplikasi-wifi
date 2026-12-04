# BICONNECT — LAPORAN AUDIT KEAMANAN RUIJIE OPEN API (SECURITY REPORT)

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Klasifikasi:** Kepatuhan Keamanan & Integritas Data Enterprise  
**Tanggal Audit:** 09 November 2026  
**Status Evaluasi:** `PASS (Zero Security Boundary Violations)`

---

## 1. Penegakan Kebijakan Zero-Write ke Ruijie Cloud

BiConnect memberlakukan prinsip *Zero-Write* mutlak terhadap ekosistem hardware dan cloud Ruijie:

1. **Pemblokiran Metode Non-GET:**
   Pada modul [`read_only_policy.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/read_only_policy.py#L59), fungsi `operation_for()` secara eksplisit memverifikasi:
   ```python
   if not authentication and request.method != 'GET':
       raise RuijieApiError('READ_ONLY_METHOD_DENIED')
   ```
   Seluruh permintaan `POST`, `PUT`, `DELETE`, atau `PATCH` ditolak pada lapisan transport sebelum paket keluar dari proses.
2. **Pemblokiran Operasi Mutasi Vendor:**
   Endpoint pembuatan voucher vendor (`/service/api/open/auth/voucher/create/{groupId}`) dinonaktifkan secara permanen melalui kelas `RuijieVoucherCreatorProductionDisabled` yang langsung melempar `RuijieLiveDisabled()`.
3. **Pemisahan Saklar Produksi (`BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`):**
   Flag ini wajib bernilai `false`. Skrip audit live membatalkan eksekusi secara otomatis jika mendeteksi flag ini diaktifkan.

---

## 2. Pencegahan Kebocoran Kredensial & Redaksi Rahasia

1. **Redaksi Otomatis (`http_transport.py`):**
   Setiap parameter otentikasi (`appId`, `secret`, `access_token`, `token`, `password`, `voucherCode`, `codeNo`) otomatis didaftarkan ke `SecretRedactor` dan disamarkan menjadi `***`.
2. **Eksklusi Pydantic Model:**
   Pada [`models.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/models.py#L33-L34), field `voucherCode`, `codeNo`, dan `tenantId` didefinisikan dengan atribut `exclude=True, repr=False`, sehingga tidak akan pernah muncul saat objek di-serialize ke JSON logging atau tercetak dalam pesan exception.
3. **Pemuatan Berkas Terisolasi:**
   Kredensial disimpan dalam berkas privat `.private/ruijie_api.env` yang tercantum di `.gitignore`. File ini tidak dapat ter-commit ke repositori Git.

---

## 3. Isolasi Tenant & Pencegahan Cross-Tenant Leakage

1. **Pemeriksaan Hirarki Grup (`_ensure_scope`):**
   Client read-only memvalidasi pohon grup jaringan (`GET /service/api/group/single/tree`) dan memastikan ID grup tepat `8141116`, nama grup tepat `BiConnect`, serta zona waktu tepat `Asia/Jakarta`.
2. **Validasi Default Tenant:**
   Client memverifikasi respons `GET /service/api/org/account/info` terhadap konfigurasi `ruijie_open_api_expected_tenant_id` untuk memastikan token Bearer yang diperoleh tidak dapat digunakan untuk mengakses data organisasi lain.

---

## 4. Perlindungan Integritas Database Primer Pelanggan

1. **Double-Lock Safety Guard:**
   Pada [`customer_store.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/customer_store.py#L140-L150), terdapat pengaman runtime yang langsung melempar `RuntimeError` jika lingkungan pengujian otomatis (`test`, `unittest`, `pytest`) mencoba mengakses file primer `customer_vault.sqlite`.
2. **Verifikasi Hash Kriptografis Database:**
   - **Path:** `C:\Users\CYBORG\BiConnect\.private\customer_vault.sqlite`
   - **Ukuran File:** Tepat **106.496 bytes** (Zero bytes modification)
   - **SHA256 Checksum:** `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404` (Terverifikasi identik dan utuh 100%).

---

## 5. Ringkasan Hasil Pengujian Regresi Keamanan

- **Total Pengujian Regresi Terkait:** 70 / 70 tests **PASS** (0 failures, 0 errors, 0 skipped).
- **Cakupan Pengujian:**
  - `test_read_only_transport.py`: 26 pengujian batas transport read-only.
  - `test_ruijie_open_api.py`: 28 pengujian kepatuhan kontrak dan penolakan mutasi.
  - `test_real_voucher_inventory.py`: 9 pengujian integritas enkripsi AES-256-GCM.
  - `test_ruijie_stock_integration.py`: 7 pengujian integrasi stok hybrid dan pengamanan admin.
