# BICONNECT M10.1 — NATIVE INTERACTIVE LIVE RESULT

Follow-up M10.2: [local recovery implementation](M10_2_NATIVE_INTERACTIVE_RECOVERY.md) now prepares a separate information-only executor, native permit/store/transport and eight-attempt worker. The M10.1 NOT_STARTED outcome below is preserved. Provider inbound evidence and entitlement remain pending; its authorization was not reused and no worker/send was activated by M10.2.

**Status: LIVE_TEST_FAILED — BLOCKED_AT_PREFLIGHT (NOT_STARTED).**

Tidak ada percobaan pengiriman yang gagal: sesi LIVE tidak dimulai karena validasi kritis tidak lulus. Ini bukan PROVIDER_BLOCKED, karena provider tidak pernah diuji mengirim atau menolak native message. Hasil M10 offline dan laporan977 tes tetap dipertahankan.

## Izin dan hasil aktual

Operator secara eksplisit mengizinkan satu sesi M10.1 maksimal20menit/8outbound ke allowlist existing, hanya navigasi/informasi. Izin percakapan ini diakui; tidak meminta persetujuan ulang. Namun instruksi yang sama mewajibkan penghentian sebelum aktivasi jika validasi kritis gagal. Tidak ada permit runtime baru diterbitkan, timer sesi tidak dimulai, dan izin M8.9 tidak digunakan kembali. Bila kelak melanjutkan, status izin/single-session harus diperiksa kembali; laporan ini bukan permit operasional.

Preflight GET-only diamati **2026-10-31T00:25:41.790869Z** (30Oktober2026,17:25:41PDT). Tidak ada waktu mulai/selesai worker karena worker tidak dijalankan.

| Pemeriksaan | Bukti aktual | Status |
| --- | --- | --- |
| Autentikasi akun | GET phone-numbers HTTP200 | PASS_READ_ONLY |
| Sender |628***4667, Connected, ID/display sesuai konfigurasi | PASS_READ_ONLY |
| Identitas provider | verified_name cocok identitas yang sebelumnya disetujui; nilainya tidak disalin ke log | PASS_READ_ONLY |
| Penguji |628***4660, berbeda sender | PASS |
| Binding allowlist | HMAC phoneID/penguji/sender dengan kunci existing cocok store lama | PASS_READ_ONLY |
| Webhook | GET webhooks HTTP200, tidak aktif | PASS_READ_ONLY |
| Inbound lama | Helper resmi memvalidasi12pesan, pagination lengkap | PASS_READ_ONLY_TEXT |
| Checkpoint | prepared/fence existing tersedia; tidak diubah | PRESERVED |
| Audit/store |16audit rows, lifetime attempts5, ambiguous0 | PRESERVED |
| Worker | Tidak ditemukan proses launcher API.CO.ID; lifecycle existing STOPPED/BUDGET_EXHAUSTED | STOPPED |
| Konfigurasi | Sender mode MOCK, polling OFF; tidak diubah | PRESERVED |
| Outbound native | Kontrak terdokumentasi dan fake-HTTP tersedia; adapter runtime tetap MOCK-only | LIVE_BLOCKED |
| Inbound selected row/button | Kontrak field/envelope belum terbukti; normalizer menolak interactive | BLOCKED |
| Scope/budget pilot baru | Worker existing adalah teks/menu numerik dengan hard cap3, bukan native/8 | BLOCKED |
| Pagar transaksi native LIVE | Service simulator dapat membuat order MOCK; belum ada executor LIVE khusus navigasi saja | BLOCKED |

## Penyebab yang terbukti dari kode

1. `backend/app/integrations/whatsapp/api_co_id_interactive.py` mewarisi `ApiCoIdAdapter.authorize()`, yang mensyaratkan modeMOCK dan tepat `httpx.MockTransport`. Ini batas sengaja M10, bukan error konfigurasi yang boleh dilemahkan.
2. `normalize_provider_event()` menolak tipeinteractive dengan `INTERACTIVE_INBOUND_CONTRACT_UNVERIFIED`. Tidak ada parser selectedID resmi yang aman untuk diaktifkan.
3. `Reader.page()` hanya menormalisasi ID/waktu/teks; non-TEXT tidak membawa selectedID. Karena itu polling existing tidak cukup untuk routing native.
4. `PollStore.tick()/worker` dan launcher membatasi tiga percobaan; `--commands` hanya halo/all/menu teks. Mengubah angka3menjadi8 saja tidak memberikan scope native, keamanan baru, atau otorisasi yang benar. Budget historis tidak direset.
5. `interactive_conversation.py` adalah alur simulator voucher-only yang dapat mengonfirmasi order MOCK. Menghubungkannya langsung ke kanal nyata akan melanggar scope informasi-only. Tidak dilakukan.

## Dokumentasi provider yang diperiksa ulang

[Messages](https://docs.api.co.id/chat-api/messages/) mendokumentasikan POST `/api/v1/public/messages/send`, message_type interactive dan objek list/button/cta_url, serta window24jam. RowID dinyatakan dikembalikan dalam webhook, tetapi lokasi/envelope selectedID tidak dicontohkan pada bagian tersebut.

Contoh publik [Webhooks](https://docs.api.co.id/chat-api/webhooks/) dan [Conversations](https://docs.api.co.id/chat-api/conversations/) yang diperiksa masih teks; tidak ditemukan kontrak interactive selection di halaman tersebut. Ini batas bukti publik yang diperiksa, bukan klaim provider tidak mempunyai kemampuan itu. Tidak menyalin envelope Meta atau menafsirkan label sebagai ID.

## Hasil skenario LIVE

| Skenario | Hasil |
| --- | --- |
| Daftar Menu pada HP | NOT_RUN |
| List delapan paket | NOT_RUN |
| Reply Buttons | NOT_RUN |
| Selected row/button inbound | NOT_VERIFIED |
| Kembali/Menu | NOT_RUN |
| Inbound baru diproses |0 |
| Outbound baru |0 |
| Budget baru terpakai |0/8; tidak direservasi/diaktifkan |
| PROVIDER_ACCEPTED/DELIVERED/READ | Tidak ada bukti baru |
| Deduplikasi native LIVE | NOT_RUN; checkpoint/deduplikasi lama dipertahankan |
| Error provider | Tidak ada penolakan native; GET preflight200 |
| Fallback teks | Tidak dikirim |
| Konfirmasi penerimaan HP | Tidak diminta/diperoleh; worker tidak READY |
| Worker akhir | Tidak dimulai; worker lama STOPPED |

## Pengujian dan artefak

Tes khusus M10 dijalankan ulang menggunakan fake HTTP dan SQLite/PostgreSQL schema terisolasi: **19PASS,0FAIL,0ERROR,0SKIPPED**,21,903detik. Bukti `backend/test-output/m10-1-focused.log`. Mencakup batas payload, window, larangan socket, outcome ambigu, ownership, stale/replay, concurrency, delapan paket dan admin. Bukan pengujian native WhatsApp nyata. Regresi977 M10 tidak dijalankan ulang seluruhnya pada audit ini karena kode aplikasi tidak berubah.

Artefak private baru, tanpa credential/isi pesan: `backend/.private/m10_1_readonly.py`, `m10-1-readonly-preflight.json`, `m10-1-store-preflight.json`. Store diperiksa langsung melalui SQLite `mode=ro`, tanpa constructor queue atau checkpoint baru. Laporan M10 sebelumnya tidak ditimpa.

Tidak ada perubahan kode aplikasi, environment, webhook, DNS, website, pembayaran, Ruijie, data operasional, commit/push atau deployment. Tidak ada sender diaktifkan, proactive message, history replay, atau outbound retry.

## Langkah minimum untuk membuka blocker

1. Dapatkan contoh resmi tersanitasi list_reply dan button_reply dari API.CO.ID untuk GET polling yang dipakai, termasuk messageID, sender scope, timestamp, selectedID dan korelasi pesan asal. Konfirmasi entitlement akun. Jangan meminta atau menyertakan credential.
2. Implementasikan/ujikan normalisasi berdasarkan bukti tersebut; pertahankan autentikasi, scope, dedup dan validasi context. Jika hanya webhook didukung, perubahan webhook memerlukan izin terpisah karena dilarang pada sesi ini.
3. Siapkan executor native informasi-only yang memblokir pembelian/konfirmasi/pembayaran/voucher di server. Jangan menghubungkan langsung simulator purchase ke LIVE.
4. Tambahkan approval scope native dan batas per-session delapan/20menit tanpa melemahkan cap tiga pada worker lama. Uji history fence, atomic reservation, expiry, STOP, restart, ambiguous send dan penghentian budget memakai fake transport terlebih dahulu.
5. Jalankan preflight ulang; hanya setelah semua kontrol lulus boleh memulai sesi yang masih memiliki otorisasi sah. Jangan meminta operator mengirim Halo sebelum status worker benar-benar RUNNING.
