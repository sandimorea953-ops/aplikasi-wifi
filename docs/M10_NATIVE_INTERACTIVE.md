# M10 — menu WhatsApp interaktif

M10.2 follow-up: [isolated native information-only recovery](M10_2_NATIVE_INTERACTIVE_RECOVERY.md) prepares scoped transport, durable eight-attempt worker and vendor adapter boundary. This is additive; M10's simulator and977-test result below remain historical evidence. Native inbound/entitlement still pending and no LIVE activation is performed.

**INTERACTIVE_OFFLINE_READY — LIVE_UNVERIFIED**. LIVE tidak diaktifkan. Tidak ada izin M8.9 yang digunakan ulang.

## Kontrak provider dan batas bukti

Dokumentasi [Chat API Messages](https://docs.api.co.id/chat-api/messages/) mendokumentasikan `POST https://chat.api.co.id/api/v1/public/messages/send`, Bearer token, `phone_number`, `channel: whatsapp`, `whatsapp_phone_number_id`, `message_type: interactive`, dan objek `interactive` bertipe `list`, `button`, atau `cta_url`. Adapter baru menggunakan kontrak tersebut melalui `httpx.MockTransport`; adapter ini sengaja menolak socket LIVE. Tidak ada klaim native message telah diterima HP.

Validasi runtime: body 1024 karakter, header/footer 60, list trigger 20, section 24, row title 24/description 72/ID 200, reply title 20/ID 256. Batas konservatif 10 row total dan tiga reply button, ID unik. CTA hanya HTTPS tanpa userinfo. CTA belum digunakan dalam alur pembelian atau pembayaran.

[Webhooks](https://docs.api.co.id/chat-api/webhooks/) dan [Conversations](https://docs.api.co.id/chat-api/conversations/) menyediakan contoh teks. Lokasi field ID row/button pada respons native inbound **UNVERIFIED/BLOCKED**. Pernyataan bahwa ID dikembalikan bukan bukti envelope JSON tertentu. Normalizer menerima fixture TEXT terdokumentasi dan menolak native inbound sampai ada contoh resmi yang tervalidasi. Tidak menyalin envelope Meta ke API.CO.ID. Signature webhook, autentikasi polling dan pemeriksaan scope tetap tanggung jawab boundary existing sebelum normalisasi.

Koneksi akun Chat API melalui GET tidak membuktikan entitlement native interactive atau kontrak selection. Sebelum pengujian LIVE berikutnya, vendor harus memastikan entitlement, inbound list/button untuk polling/webhook, pagination, serta status delivery. Format event internal simulator bukan klaim payload vendor.

## Arsitektur lokal

`interactive_messages.py` adalah kontrak wire bertipe yang juga dipakai adapter outbound. `interactive_conversation.py` menyimpan view dan aksi terenkripsi di outbox existing (`M10_VIEW`, `M10_CLICK`), tanpa tabel baru atau migrasi. Simulator merender wire list/button yang sama dan mengirim context/selection ID ke backend, lalu memakai FSM `voucher_purchase.py` existing. Ini bukan menu dekoratif terpisah.

Menu memiliki delapan layanan dan delapan paket dari katalog otoritatif. Paket 140/190 GB tetap MOCK ONLY, kapasitas dua/tiga perangkat. Menu list memakai logical package ID stabil dengan envelope context acak; angka teks lama `Paket → 2 → 14HARI_50GB` tetap berlaku. Tidak meminta username/password atau renewal akun.

View TTL sepuluh menit, terikat actor, state, urutan, pesan terakhir, order/stage, dan revision snapshot perangkat terpilih. Hanya view terbaru sah. Capability percakapan dan autentikasi operator diperlukan. Klik salah actor/ID, stale, forged dan expired ditolak. Claim klik persisten sebelum aksi, replay dengan ID sama mengembalikan hasil sama; payload berbeda ditolak. Serialize PostgreSQL existing melindungi klik paralel lintas commit. Checkout snapshot existing melindungi recovery setelah crash. Tidak ada HTTP eksternal di transaksi database.

Endpoint lokal:

- `POST /bot/sessions/{id}/interactive/open` — buka view, Bearer operator dan X-Bot-Session.
- `POST /bot/sessions/{id}/interactive/select` — `context_id`, `selection_id`, `message_id`.
- `POST /admin/interactive/menu` — autentikasi server dashboard existing.
- `POST /admin/interactive/select` — signed context admin, TTL sepuluh menit, pilihan read-only allowlist.

Menu admin memiliki sembilan pilihan, tidak pernah dirutekan dari menu pelanggan. Menu dashboard MOCK memakai autentikasi Basic server existing; ini **bukan** bukti individual WhatsApp admin terverifikasi. Jalur admin WhatsApp nyata tetap BLOCKED sampai identitas/otorisasi channel tervalidasi; mengetahui nomor telepon tidak memberi hak admin. Counter berasal dari database; ringkasan audit diberi nama audit, bukan dianggap jumlah tiket.

## Kuota, perangkat dan bantuan

Pemilihan voucher dibatasi milik percakapan, maksimal sepuluh terbaru (riwayat teks untuk halaman lain). UNKNOWN tetap UNKNOWN. Snapshot perangkat hanya dibaca bila mock sesi memang tersedia; menu tidak menciptakan perangkat/kuota fiktif. MAC disamarkan. Status Offline tidak berarti Unbound. Pilihan perangkat → Ajukan Lepas → Konfirmasi membuat tiket MOCK existing, bukan operasi gateway. Kick Offline tetap terpisah melalui panel pemulihan berverifikasi existing. Tidak memanggil reset voucher, mengubah kuota, expiry atau paket.

## Pengiriman dan fallback

Native outbound memerlukan waktu inbound terverifikasi dalam 24 jam, capability yang dikonfirmasi dan transport MOCK. Fallback teks hanya dipilih sebelum mencoba native send bila capability belum tersedia. Sesudah POST error/timeout/schema ambigu, tidak ada fallback/retry otomatis. Di luar 24 jam ditolak; tidak mengirim teks biasa sebagai cara melewati aturan template. Tidak ada template approved yang diasumsikan tersedia.

DEMO tidak menghubungkan payment/voucher mock ke WhatsApp nyata. Worker teks LIVE existing tidak diubah menjadi native sender. Persetujuan baru yang membatasi penerima, durasi dan budget diperlukan sebelum LIVE, setelah kontrak inbound/vendor selesai.

### Read-only preflight aktual

30 Oktober 2026, 23:15:14 UTC (16:15:14 PDT): GET phone-numbers HTTP 200, sender sesuai konfigurasi dan Connected; GET webhooks HTTP 200 dan seluruh webhook yang dikembalikan nonaktif. Helper polling resmi memvalidasi 12 pesan inbound historis dengan pagination lengkap. Tidak ada pesan diproses/dibalas, checkpoint diubah, izin diterbitkan atau worker LIVE dijalankan. Pemeriksaan proses tidak menemukan launcher API.CO.ID aktif. Sender mode MOCK dan polling OFF. Bukti aman: `backend/.private/m10-readonly-preflight.json`; credential dan isi pesan tidak dicatat.

| Kemampuan | Bukti | Status |
| --- | --- | --- |
| Chat API akun/sender | GET aktual, sender cocok/Connected | VERIFIED_READ_ONLY |
| Outbound list/button/CTA | Dokumentasi resmi + fake HTTP tervalidasi | VERIFIED_OFFLINE |
| Entitlement native akun ini | GET akun tidak membuktikan hak kirim interaktif | UNVERIFIED |
| Inbound native row/button | Contoh field/envelope vendor belum tersedia | BLOCKED |
| Seleksi internal, delapan paket, checkout | API simulator + PostgreSQL + browser | OFFLINE_MOCK |
| Admin lewat nomor WhatsApp | Tidak ada binding identitas channel yang sah | BLOCKED |
| Token/izin M8.9 | Sesi historis habis, tidak digunakan | CLOSED |
| Pengiriman native/commerce nyata | Belum disetujui dan tidak dijalankan | LIVE_UNVERIFIED |

Langkah uji asli berikutnya: minta contoh payload resmi inbound list dan reply button (webhook serta polling), konfirmasi entitlement; tambahkan fixture asli yang disanitasi ke normalizer, verifikasi window/status dan security boundary offline; baru minta izin sesi baru yang membatasi penerima consent, durasi, budget dan scope. Mulai dari navigasi informasional tanpa pembayaran/voucher mock dikirim sebagai produk nyata. PROVIDER_ACCEPTED, DELIVERED/READ dan konfirmasi HP tetap dibedakan.

## Praktik lokal

Dari root workspace:

```powershell
.\Start-BiConnect-Demo.ps1
```

Jika instance lama masih berjalan, hentikan memakai `.\Stop-BiConnect-Demo.ps1`, lalu mulai lagi dengan profil yang sama. Jangan membuat ulang kunci. Simulator `http://127.0.0.1:5186`, dashboard `http://127.0.0.1:5184`.

Simulator: percakapan baru → Daftar Menu → Paket Internet → salah satu delapan paket → Beli Paket → Konfirmasi. Gunakan panel Pengujian Operator (MOCK) untuk SUCCESS terverifikasi dan alokasi/pengiriman; kembali Chat → Cek Status atau Menu → Status & Riwayat. Pembayaran/voucher selalu SIMULASI. Perangkat yang belum punya snapshot MOCK dilaporkan UNKNOWN, bukan dibuat otomatis.

Dashboard: WhatsApp & Pelanggan → Buka Menu Admin Interaktif. Data read-only; tidak ada kontrol PAID manual, reset, kick atau unbind production.

## Bukti pengujian

Regresi lengkap M10 selesai dengan `PASS_OFFLINE`, seluruh **29/29 tahap PASS**, exit 0. Bukti `backend/test-output/m8-20261030T231433Z/summary.json` (nama prefix m8 berasal dari runner existing, bukan hasil historis). Ringkasan konsolidasi `backend/test-output/m10-final-verification.json`.

| Kategori unik | Lulus | Gagal | Skipped |
| --- | ---: | ---: | ---: |
| Backend/SQLite/PostgreSQL | 750 | 0 | 0 |
| Unit frontend dan bridge | 54 | 0 | 0 |
| Browser: admin69, simulator50, website48, runtime gabungan6 | 173 | 0 | 0 |
| Total unik | 977 | 0 | 0 |

Subset M7 SQLite/PostgreSQL masing-masing21 dan final M10 masing-masing19 merupakan pengulangan kasus dalam backend750, tidak dijumlahkan kembali. Typecheck, lint, build, bundle audit seluruh frontend, pemeriksaan katalog website, bridge checks, serta tiga rehearsal actual-runtime/bridge-runtime/launcher-runtime lulus. Python AST diperiksa; tidak ada klaim Python lint/typechecker yang tidak dikonfigurasi. Dua penyesuaian akhir pada fingerprint pilihan voucher dan label counter admin juga tercakup ulang oleh focused M10 final. UI final dengan group semantics tercakup build/browser penuh.

Pengujian khusus final `backend/test-output/m10-final-focused.log`: 19 lulus, nol gagal/error/skipped, 37,523 detik, SQLite dan PostgreSQL schema terisolasi. Termasuk empat klik paralel menghasilkan satu order, duplicate/conflicting payload, cross-customer, context/session expiry, delapan perjalanan native, kuota/expiry UNKNOWN, perangkat tersamarkan, tiket MAC, admin authorization, error provider dan tanpa retry/fallback setelah outcome ambigu. Recovery membuat instance FastAPI baru dengan database/config yang sama; order yang sudah dibuat tetap satu dengan snapshot paket asli.

Browser khusus simulator: enam lulus (desktop dan mobile), `m10-browser-final.log`; browser admin: tiga lulus (desktop/mobile/tablet), `m10-admin-browser-final.log`. Percobaan awal empat kasus simulator gagal karena tes menekan summary sebelum katalog baru selesai berganti; dua kasus lain lulus. Tiga kasus admin awal gagal karena selector status tidak unik. Tes diperbaiki untuk menunggu tampilan tujuan dan memilih hasil spesifik, bukan menghapus assertion. Log awal tetap disimpan. PowerShell menandai stderr warning native pada beberapa wrapper sebagai exit nonzero meskipun ringkasan tes lulus; run final focused memakai log redirect Python dan mengembalikan exit 0.

Default DEMO lama dihentikan normal melalui Stop script, ketiga port tertutup, lalu profil yang sama dimulai ulang. Smoke HTTP simulator5186/dashboard5184/health8012 semuanya200; paket200/delapan item; admin native tanpa autentikasi401. Password admin tetap hash, tidak diambil/diganti untuk smoke. Autentikasi admin positif diuji pada schema/browser terisolasi. Bukti `backend/.private/m10-default-demo-readiness.json`.

Store pilot dibaca dengan SQLite `mode=ro`: lifetime attempts tetap5, lifecycle STOPPED/BUDGET_EXHAUSTED, ambiguous0. Tidak membuka store lewat constructor yang dapat memutasi checkpoint. Pengiriman M10 nyata0. Tidak ada migrasi main, penggantian secret, perubahan pembayaran/Ruijie, commit/push atau deployment.

## File aplikasi dan pengujian

Baru:

- `backend/app/domain/interactive_messages.py`
- `backend/app/integrations/whatsapp/api_co_id_interactive.py`
- `backend/app/services/interactive_conversation.py`
- `backend/app/api/interactive.py`
- `backend/app/api/interactive_admin.py`
- `backend/tests/test_m10_interactive.py`
- `whatsapp-bot/src/InteractiveMenu.tsx`
- `whatsapp-bot/tests/interactive.spec.ts`
- `admin-dashboard/src/components/AdminNativeMenu.tsx`
- Dokumen M10 ini.

Diperbarui:

- `backend/app/main.py` — memasang router lokal.
- `whatsapp-bot/src/App.tsx` dan `src/styles.css` — renderer native responsif.
- `admin-dashboard/src/components/Communications.tsx`, `src/lib/api.ts` dan `tests/admin.spec.ts` — menu admin serta tes.
- `docs/DEVELOPMENT.md`, `docs/ADMIN_DASHBOARD.md`, `docs/BICONNECT_HANDS_ON_GUIDE.md` — tautan/panduan.

Artifact log/hasil dan helper GET-only lokal berada dalam direktori private/test-output yang diabaikan Git. Tidak ada secret dimasukkan ke source atau dokumen; nilai konfigurasi privat dibandingkan dengan 19 file perubahan dan tidak ditemukan kecocokan. Audit tersebut bukan klaim tidak mungkin ada secret lain di seluruh riwayat proyek.
