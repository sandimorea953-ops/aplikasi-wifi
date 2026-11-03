# M5 - Operasi pelanggan dan admin voucher (MOCK)

Tanggal verifikasi: 28 Oktober 2026. Melanjutkan [M4 voucher-only](M4_CUSTOMER_PURCHASE.md); tidak membangun sistem akun atau renewal baru.

## Alur pelanggan

Simulator tetap memakai `POST /bot/voucher-sessions`. Identitas lokal adalah kapabilitas sesi acak yang hash-nya disimpan server, bukan nomor telepon dari payload. Seluruh route pelanggan memerlukan Bearer operator simulator dan `X-Bot-Session`; ID order saja tidak memberikan akses. Riwayat dibatasi pada `VoucherPurchase.conversation_id` milik sesi. Setelah 24 jam sesi ditolak 401; buat sesi baru dan gunakan mekanisme ownership voucher existing untuk bantuan, bukan menebak nomor pelanggan. Penggabungan riwayat lintas sesi/nomor tidak dilakukan otomatis.

Perintah: `menu`, `paket` / `beli paket`, kode/nomor paket, `konfirmasi`, `status`, `riwayat` / `riwayat pembelian`, `pembayaran`, `pengiriman`, `kirim ulang`, `batalkan pesanan`, `admin`, dan bantuan login ulang existing. `menu` memulihkan state percakapan tanpa menghapus order. `batal` membatalkan pilihan sebelum konfirmasi; `batalkan pesanan` secara eksplisit membatalkan order terakhir yang belum dibayar melalui processor DOKU mock existing. Order PAID tidak dapat dibatalkan lewat jalur ini.

Panel **Riwayat pembelian voucher** menyediakan pagination, status pembayaran/pengiriman, pembatalan order eligible, dan tombol kirim ulang MOCK. Tidak ada input username/password. Data penggunaan, aktivasi, sisa kuota, dan expiry tidak diturunkan dari waktu pembelian: tetap `UNKNOWN`/null.

## Endpoint

| Method | Path | Kontrol |
| --- | --- | --- |
| GET | `/bot/sessions/{session_id}/orders?page=1&page_size=10` | Sesi sendiri; maksimal 50/page |
| GET | `/bot/sessions/{session_id}/orders/{order_id}` | Order harus milik sesi; lainnya 404 |
| POST | `/bot/sessions/{session_id}/orders/{order_id}/cancel` | Unpaid + DOKU mock pending saja |
| POST | `/bot/sessions/{session_id}/orders/{order_id}/redeliver` | Body `request_key`; PAID/SUCCESS + alokasi existing |
| GET | `/admin/operations` | Admin Basic existing; dry-run, stage filter, pagination |
| GET | `/admin/operations/events?page=1` | Admin; 20 event terbaru/page |
| POST | `/admin/operations/orders/{order_id}/actions` | Admin + kapabilitas operator MOCK lokal |
| POST | `/admin/operations/intents` | Admin, konfirmasi eksplisit, read-only, local MOCK |

Response riwayat/rekonsiliasi divalidasi typed Pydantic; proyeksi sengaja tidak memuat kode, ciphertext, token atau secret. Status pembayaran, alokasi, pengiriman, dan `fulfillment_stage` disajikan terpisah tanpa mengganti enum historis. Admin frontend menolak sumber selain MOCK untuk endpoint operasi ini.

## Redelivery dan konsistensi

Gunakan request key yang sama untuk retry. Outbox `REDELIVERY` memakai referensi HMAC order+key, stable delivery ID dan encrypted metadata. Sukses yang diulang mengembalikan `duplicate=true`; tidak mengirim ulang lagi. Kode yang sama dibuka hanya untuk recipient mock internal, tidak dikembalikan oleh endpoint operasi atau dimasukkan ke chat/log.

Lock existing `bot.serialize` meliputi transaksi dan commit: PostgreSQL advisory lock lintas proses, SQLite lock lokal untuk tes. Hanya satu request paralel dengan key yang sama mengirim. Alokasi inventory tidak dipanggil oleh redelivery. Maksimal tiga attempt per event dan maksimum tiga attempt redelivery per order; key baru tidak melewati batas order. Cooldown request baru 60 detik per sesi; retry gagal memakai backoff 2^attempt detik. Limit yang habis memerlukan pemeriksaan admin, tidak mereset voucher.

Outbox/audit disimpan dalam tabel existing, bukan antrean in-memory baru. `OPS_AUDIT` mencatat actor server, action, order, outcome, UUID dan timestamp; metadata dienkripsi dan tidak berisi kode voucher. Append-only secara logika aplikasi, **bukan** klaim immutable terhadap DB owner/superuser. Pada crash setelah fake send sebelum commit, stable ID diteruskan untuk dedup; jaminan exactly-once provider nyata belum tersedia dan tidak diklaim.

## Workflow admin

Dashboard lokal -> **Operasi Voucher**. Default hanya membaca rekonsiliasi. Filter stage dan pagination, lihat kondisi PAID_NOT_ALLOCATED, ALLOCATED_NOT_DELIVERED, ALLOCATION_FAILED/DELIVERY_FAILED, PROVIDER_STATUS_UNKNOWN, STALE_PENDING (>24 jam), dan INVENTORY_MISMATCH. Urutan terbaru dahulu. Stok, ledger, payment, job, dan delivery detail existing tetap tersedia di halaman masing-masing. Audit operasi terbaru ditampilkan tanpa credential.

Untuk aksi, buka **Aktifkan aksi operator lokal MOCK** dan isi kapabilitas operator lokal milik Anda. Nilainya hanya di memori, bukan localStorage/URL. Backend tetap memeriksa admin dan `X-Simulator-Key`, lingkungan development/test serta Ruijie mode mock. Aksi yang tersedia: `RETRY_MOCK`, `REDELIVER`, `MANUAL_ATTENTION`, disertai `confirmed=true` dan `request_key`. Key sama dengan order/aksi berbeda ditolak 409. Audit intent dicommit sebelum proses dan outcome dicatat sesudahnya. Tidak ada aksi PAID, perubahan nominal atau operasi Ruijie nyata.

Retry allocation/delivery memanggil processor voucher existing dengan purchase yang dipilih secara eksplisit, termasuk order historis; tidak memproses order terbaru yang berbeda. Manual attention merupakan event audit, bukan perubahan financial status. Shared Basic login ini tidak diberi wewenang mengeluarkan permit LIVE; mekanisme individual approval Ruijie tetap terpisah dan tidak diubah.

`/admin/operations/intents` menerima order ID konteks, `confirmed=true`, serta `STATUS`, `INVENTORY`, `NETWORK_DEVICES`, atau `NETWORK_CLIENTS`. Ini fondasi routing operator server-side, **bukan WhatsApp admin aktif**. Network reader memakai boundary Ruijie existing: tanpa konfigurasi/izin, 503; tidak fallback diam-diam. Perintah mutasi tidak masuk allowlist.

## Rekonsiliasi dan keterbatasan

Laporan selalu `dry_run=true`; GET tidak mengubah data. Recovery hanya melalui POST eksplisit untuk MOCK lokal. Tidak ada scheduler/bulk auto-repair production. Pemeriksaan inventory memakai relasi/status yang tersimpan; tidak mengarang bukti saldo historis. Webhook berulang tetap didedup processor existing; jumlah semua percobaan webhook historis tidak dapat direkonstruksi dari event unik. Replay baru pada endpoint DOKU mock yang terkait voucher dicatat sebagai PAYMENT_REPLAY pada OPS_AUDIT. Rekonsiliasi memeriksa maksimal 1.000 event terbaru: duplicate_callback_observed=True adalah bukti teramati; jika tidak ditemukan nilainya null/UNKNOWN, bukan nol historis.

Audit dan operasi bergantung pada key enkripsi lokal existing: jangan mengganti key tanpa prosedur migrasi/backup. Database down, invalid encryption, dan provider failure tidak diartikan sebagai sukses. Database privileges/tamper-evident audit Ruijie existing tidak diperluas menjadi klaim jaminan yang sama bagi outbox bot.

## Pengujian

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --all
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --sqlite --all
```

Runner pertama memakai PostgreSQL development pada schema test miliknya sendiri, bukan tabel operasional. Migrations existing diterapkan hanya di schema terisolasi. Runner SQLite tidak membutuhkan credential, tetapi bukan bukti locking PostgreSQL. Hasil final ada di [laporan gabungan](M4_M5_M6_FINAL_ENGINEERING_REPORT.md).

Untuk menjalankan kedua UI pada satu backend: ` .\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --with-admin`. Admin http://127.0.0.1:5174, simulator http://127.0.0.1:5176. Credential admin ditentukan operator melalui prompt lokal; jangan kirim ke chat. Launcher existing menjalankan migrasi development saat startup; tidak dijalankan pada database operasional selama pekerjaan ini.
