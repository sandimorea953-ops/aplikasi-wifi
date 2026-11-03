# M7.1 - Layanan mandiri voucher (MOCK)

Tanggal: 28 Oktober 2026. Melanjutkan M4-M6, tetap **voucher-only**. Tidak ada pembelian akun, pemilihan username, renewal, atau aktivasi otomatis dari pembayaran.

## Arsitektur dan ownership

`voucher_purchase.transition` memanggil `self_service.command`; simulator dan fake Meta tetap memakai `bot.message` yang sama. Purchase/history/redelivery/payment/inventory tidak dibuat ulang. `owned_target` dan repository ownership existing dipakai untuk setiap lookup. Caller phone number tidak membuktikan kepemilikan. Voucher berbeda memiliki telemetry/lifecycle sendiri; UUID bridge historis BotAccount bukan akun pelanggan baru dan field active bridge bukan status aktivasi voucher.

Data penggunaan tersimpan pada `voucher_telemetry_mock`, terpisah dari harga, order, payment, delivery dan session-recovery fixture. Tidak mengubah service pemulihan sesi atau kuota voucher lama. Voucher yang baru delivered tanpa activation event diproyeksikan UNUSED dalam **kebijakan simulasi**, tanpa timestamp aktivasi/expiry, used quota atau jumlah klien rekaan.

## Menu dan API

Menu: Beli Voucher, Cek Kuota, Cek Masa Aktif, Status Voucher, Perangkat Aktif, Riwayat Pembelian, Kirim Ulang Voucher, Bantuan WiFi, Hubungi Admin, Pengaturan Notifikasi. Nama menu diteruskan ke alur M4/M5 bila sudah tersedia. Perintah bantuan `voucher sedang digunakan` tetap menuju alur recovery existing. `menu` memulihkan percakapan tanpa menghapus order.

Semua endpoint pelanggan memerlukan operator simulator lokal dan `X-Bot-Session` yang cocok; sesi existing memiliki TTL24jam:

| Method | Path relatif `/bot/sessions/{session_id}` | Tujuan |
| --- | --- | --- |
| GET | `/vouchers?page=1` | Voucher owned, 10/page |
| GET | `/vouchers/{voucher_id}/usage` | Proyeksi usage yang aman |
| POST | `/vouchers/{voucher_id}/mock-activation` | Fixture aktivasi eksplisit; bukan Ruijie |
| POST | `/mock-usage` | Injeksi DTO Usage MOCK oleh operator simulator |
| GET/POST | `/notification-preferences` | Consent operasional/promosi terpisah |
| GET | `/notifications` | Maksimal50 job milik sesi |
| POST | `/notifications/action` | Konteks BUY/NOT_NOW tervalidasi |
| POST | `/notifications/{job_id}/mock-status` | Receipt simulator; SENT bukan DELIVERED |

Beberapa voucher: bot meminta `voucher <ID>` sebelum memilih otomatis. Pilihan tetap diverifikasi ulang saat lookup; ID voucher orang lain tidak membuka data. Tidak mengembalikan raw voucher/getList, kode, ciphertext, IP/MAC atau credential.

## Normalisasi

`Usage` mengadopsi provenance existing dengan source wajib MOCK. Timestamp wajib memiliki offset; internal UTC, pesan WIB melalui Asia/Jakarta. Freshness maksimum30menit. Partial/stale tidak dijadikan data lengkap/terkini.

- Remaining hanya dihitung untuk total/used diketahui, satuan MB dinyatakan verified oleh fixture, snapshot fresh dan complete, tanpa anomali.
- UNKNOWN/null tetap UNKNOWN; tidak dianggap0.
- used > total menghasilkan USED_EXCEEDS_TOTAL, remaining null; tidak mengembalikan angka negatif sebagai valid.
- quota0 tanpa semantik unlimited yang terverifikasi menghasilkan ZERO_QUOTA_SEMANTICS_UNVERIFIED. `unlimited_verified=true` menampilkan Tidak dibatasi.
- current_clients dan max_clients terpisah; unknown aktif bukan0 atau sama dengan kapasitas.
- UNUSED/IN_USE/EXPIRED/UNKNOWN terpisah dari PAID dan delivery. Expiry tidak diturunkan dari purchase/payment timestamp.
- Lifecycle hanya valid bila fixture secara eksplisit membuktikan activation+expiry, expiry > activation, fresh/complete. Fake activation menghitung expiry dari activation event + durasi snapshot, bukan tanggal pembelian. Aktivasi ulang dengan event berbeda ditolak agar tidak reset/extend.

Adapter `vendor_usage_page` menerima **voucherData.code=0, voucherData.list, voucherData.count**, memakai `RemoteVoucher` existing dan enum status manual1/2/3. Root list bukan kontrak yang sama. Code fields tidak ikut dump. Timestamp vendor yang ambigu tetap null tanpa verifikasi format/unit; unlimited tidak ditebak dari quota0.

## UI dan demonstrasi

Panel Layanan mandiri voucher MOCK menampilkan pemilihan voucher, quota progress bila valid, expiry, status dan jumlah perangkat. Semua normal data berasal dari backend. Kontrol aktivasi berada dalam bagian khusus operator dan tidak berjalan otomatis. Tombol H-1 membuat **fake activation lampau** untuk demonstrasi; tidak membuktikan pemakaian Ruijie nyata. Aktivasi fixture yang sudah ada tidak direset oleh tombol kedua.

Tes dan instruksi lengkap: [laporan M7](M7_FINAL_ENGINEERING_REPORT.md), [expiry/repurchase](M7_EXPIRY_AND_REPURCHASE.md).
