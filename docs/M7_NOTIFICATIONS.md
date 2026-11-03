# M7.3 - Notifikasi network, stock dan support (MOCK)

Tanggal: 28 Oktober 2026. Semua pengiriman melalui fake Cloud API dengan exact httpx.MockTransport; sender nyata tetap disabled.

## Deteksi snapshot

- Snapshot pertama menjadi baseline, bukan bukti outage.
- Transisi ONLINE/OFFLINE, recovery, AP/Switch offline dan restart-count meningkat >=2 dapat menghasilkan alert.
- Evidence stale/partial atau jarak baseline >15menit tidak dipakai untuk mengarang transisi terkini.
- Satu jenis transisi per device per bucket15menit; duplicate snapshot tidak membuat job baru. Poll minimum60detik memberi batas cadence. Persistent offline memiliki cooldown15menit konservatif; tidak spam setiap poll.
- Scheduler juga mendeteksi cache stale/UNKNOWN ketika tidak ada snapshot baru, menghasilkan peringatan monitoring, bukan klaim perangkat pasti offline.

Alert tidak memanggil gateway, kick atau unbind. Provider device event/log fixture terpisah dari riwayat gateway yang belum diambil.

## Stock, order dan daily

Threshold stock configurable default2. AVAILABLE <= threshold memicu LOW_STOCK atau OUT_OF_STOCK dengan dedup package+condition+jam. Order PAID_NOT_ALLOCATED / ALLOCATED_NOT_DELIVERED / DELIVERY_FAILED dari rekonsiliasi existing menghasilkan alert pemeriksaan. Tidak mengganti voucher atau menandai pembayaran manual.

Daily summary dedup per tanggal WIB, berisi device observations, current client count, verified-unit traffic, stock per paket, order problems dan evidence gangguan yang tersedia. Selalu diberi DATA_INCOMPLETE selama snapshot tidak membuktikan histori harian kontinu. Bukan total klien unik atau uptime sebenarnya.

## Scheduler dan durability

`notification_jobs_mock` menggunakan unique dedup_key, foreign keys, bounded attempt check dan status check. Tersedia SCHEDULED, READY, SENDING, SENT, DELIVERED, FAILED, RETRY_PENDING, CANCELLED, EXPIRED. SENT tidak otomatis DELIVERED. Receipt fake yang terautentikasi atau signed fake Meta status diperlukan; callback terlambat tidak menurunkan delivered menjadi sent.

Existing `bot.serialize` menggunakan PostgreSQL advisory lock lintas proses yang bertahan melewati commit. Keputusan plan/send diserialisasi; unique key tetap menjaga integritas DB. Intent SENDING disimpan sebelum fake send. Crash saat outcome ambigu menjadi FAILED/AMBIGUOUS_AFTER_RESTART, tidak resend otomatis. Ini fail-closed, bukan klaim exactly-once provider production.

429 memakai bounded Retry-After, maksimal3attempt dan re-evaluation sebelum retry. Timeout/5xx ambigu dan permanent authorization failure tidak otomatis diulang. Local scheduler hanya memanggil fake transport; tidak ada SQL row lock yang sengaja ditahan untuk outbound produksi. Aktivasinya bukan sebuah jalur LIVE.

Jalankan acceptance terisolasi terlebih dahulu:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_m7.py
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_m7.py --postgres
```

Untuk operator yang secara eksplisit ingin scheduler pada **DB MOCK development miliknya yang sudah dimigrasi**:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_m7.py --scheduler --watch
```

Proses tick otomatis setiap900detik tanpa pesan pelanggan. CLI hanya menerima PostgreSQL loopback development, membaca konfigurasi backend/.env dan .env.bot.local, menolak production, tidak menjalankan migrasi, dan tidak mencetak credential. Jalur scheduler operasional ini **tidak dijalankan** selama engineering; yang diuji adalah fungsi tick pada resource terisolasi. Test clock/activation fixture tidak boleh dianggap clock vendor nyata.

## Support pelanggan

Bantuan WiFi meliputi kode tidak diterima, voucher tidak dapat dipakai, lambat, WiFi tidak terhubung, expired dan pembayaran. Kasus diberi nomor acak persisten dalam audit dan diarahkan ke riwayat/payment/delivery, recovery ownership atau admin. Tidak menjanjikan auto-fix dari CPU, IP/MAC atau status yang tidak terbukti. Mengetahui kode voucher tidak memberikan izin memutus sesi.

`M7_AUDIT` memuat actor server, action, reference, outcome dan waktu dalam existing encrypted outbox. Tidak menyimpan plaintext code/password/token. Audit append-only secara logika aplikasi, bukan immutable terhadap DB owner. Boundary individual permit/audit Ruijie tetap tidak diubah.

Hasil aktual: [laporan final](M7_FINAL_ENGINEERING_REPORT.md).

Untuk channel fake Meta, recipient reminder diambil dari binding sender yang terenkripsi setelah signed inbound, bukan dari nomor payload tanpa autentikasi atau identitas baru yang ditebak. Binding yang belum valid ditolak; tidak fallback ke pelanggan lain. Tes E2E memeriksa bahwa seluruh send voucher/reminder tetap menuju test-alice yang terautentikasi. Simulator lokal memakai identitas test-customer sesuai kapabilitas sesinya.
