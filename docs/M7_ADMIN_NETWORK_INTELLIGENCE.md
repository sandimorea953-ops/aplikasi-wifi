# M7.2 - Admin Network Intelligence (OFFLINE ONLY)

Tanggal: 28 Oktober 2026. Sumber baru **MOCK**, bukan hasil jaringan LIVE.

## Jalur admin dan keamanan

Dashboard menggunakan `/admin/m7/*` dengan autentikasi Basic admin existing, role administrator tervalidasi server, local development/test dan mode Ruijie mock. Customer Bearer/session tidak memberikan hak admin. Nama/role dari payload tidak dipercaya. Command allowlist, konfirmasi dan audit M7_AUDIT berlaku; command dibatasi30/menit pada context admin lokal bersama. Ini bukan issuer permit LIVE atau pengganti individual approval gate Ruijie.

`POST /admin/m7/meta/fake-webhook` menambahkan signature Meta test dan identitas fixture `test-admin`, scope `offline-phone`, dedup message ID/fingerprint dan fake outbound. Customer fake webhook tetap terpisah. Replay identik yang sukses tidak mengirim lagi; eksekusi ambiguous tidak di-resend otomatis. Tidak ada nomor admin production yang disimpulkan dari nomor pelanggan.

| Endpoint | Fungsi |
| --- | --- |
| GET `/admin/m7/overview?page=1` | Network, notification queue20/page, audit terbaru |
| POST `/admin/m7/network/mock-snapshot` | DTO snapshot MOCK eksplisit; scope server harus cocok |
| POST `/admin/m7/commands` | Command allowlist + confirmed=true |
| POST `/admin/m7/mock-scheduler/tick` | Stock/network/daily alerts dan reminder fake |
| POST `/admin/m7/meta/fake-webhook` | Admin WhatsApp fixture + Basic auth + signature |

Command: RINGKASAN_JARINGAN, GATEWAY, ACCESS_POINTS, SWITCH, PENGGUNA_ONLINE, TRAFIK, TOP_TRAFFIC, CPU_RAM, WAN_LAN, PORT_POE, RIWAYAT_GANGGUAN, INVENTORY, VOUCHER_STATUS, PESANAN_BERMASALAH, LAPORAN_HARIAN, BANTUAN. Payload KICK/reset/config mutation ditolak; tidak menambah allowlist POST Ruijie.

## Data dan provenance

`network_observations_mock` menyimpan snapshot typed teredaksi, key unik dan timestamp; tidak menyimpan raw client/voucher response. ID perangkat dimasking pada proyeksi admin, MAC/IP pelanggan tidak dipakai untuk mengaitkan konsumsi voucher. Maksimal100device/snapshot. Unknown/null tetap dipertahankan.

Freshness network/device maksimal5menit dan collection harus complete sebelum status ONLINE/OFFLINE diklaim sebagai observasi terkini. Snapshot lama ditolak, duplikasi key identik diterima, payload berbeda409. Child observation future/stale tidak menjadi status online yang valid. Jumlah klien adalah **current snapshot**, bukan total pelanggan unik harian.

Traffic MB/top rank hanya dipakai jika unit fixture verified, disertai periode SNAPSHOT_CUMULATIVE/LAST_24_HOURS/UNKNOWN. Tidak diubah menjadi bandwidth realtime atau konsumsi voucher pelanggan. CPU/RAM0 valid; angka di luar0..100 ditolak. CPU saja bukan diagnosis lag; label POSSIBLE_CAUSE_ONLY berlaku. WAN/LAN, port/PoE dan power tersedia bila diisi fixture tervalidasi; power dengan unit unverified tetap null. App traffic/peak yang belum memiliki evidence tetap UNKNOWN.

Inventory/allocated/order problems bersumber database BiConnect. Voucher counts berasal maksimum500 stored mock telemetry, bukan jumlah voucher Ruijie atau stok aman untuk dijual. Daily report DATA_INCOMPLETE bila observasi tidak kontinu; bukan klaim uptime atau metrik harian lengkap.

## Budget dan caching

Kebijakan lokal: default1.000 **accepted MOCK snapshot polls** dalam rolling24jam, maksimal konfigurasi5.000; minimum60detik antar snapshot. Read command memakai cache database, bukan outbound poll. Snapshot duplicate tidak menghabiskan accepted-poll budget. Semua enforcement diserialisasi dengan shared PostgreSQL lock existing. Bukan implementasi/konfirmasi reset quota vendor. Batas vendor yang dilaporkan50concurrent requests/second,5.000/day dan restriction24jam tetap memerlukan klarifikasi.

## Kontrak Ruijie

Manual lokal `Downloads/Ruijie Cloud Document Center.html` memuat V2.0.3, voucherData dan path terkait. Evidence ini **dokumen**, bukan entitlement atau hasil credential validation.

| Operasi | Evidence/kontrak | LIVE |
| --- | --- | --- |
| Tenant/network, device inventory, current clients | Reader dan GET contracts M3 existing dipertahankan | BLOCKED |
| Voucher List | GET `/service/api/open/auth/voucher/getList/{groupId}`; nested voucherData | BLOCKED; raw code tidak untuk pelanggan |
| Current clients | GET `/service/api/open/v1/dev/user/current-user` | BLOCKED; association unverified |
| Device history | GET `/service/api/open/v1/dev/{sn}/devicemgtlogs` pada manual | BLOCKED; tidak diakses |
| CPU/memory, flow, ports/PoE, application stats | M7 normalized mock DTO; exact per-operation vendor response/units/permission belum disertifikasi | BLOCKED |
| POST history/statistical query | Tidak dimasukkan ke GET-only allowlist | BLOCKED |
| Create/reset/kick/unbind/configuration | Tidak diimplementasikan sebagai operasi LIVE | BLOCKED |

## GUI lokal

Dashboard -> Network Intelligence. Default unknown sampai snapshot mock tersedia. Bagian Kontrol snapshot khusus operator MOCK membuat tiga **device fixture sintetis** hanya atas klik operator, dengan scope yang diisi sesuai konfigurasi server; bukan inventaris nyata. Tunggu interval sebelum mengubah fixture ONLINE ke OFFLINE. Command menampilkan respons monitoring bergaya pesan WhatsApp. Queue, failure, alert dan audit terlihat tanpa code/password. Lihat [notifikasi](M7_NOTIFICATIONS.md) dan [laporan](M7_FINAL_ENGINEERING_REPORT.md).
