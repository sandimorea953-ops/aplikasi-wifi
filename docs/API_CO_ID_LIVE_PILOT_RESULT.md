# M8.6 — Audit dan penutupan live pilot

Audit: 30 Oktober 2026, sekitar 21:45 WIB. **Status keseluruhan PARTIAL. Halo dan Paket REAL_MESSAGE_PASS berdasarkan laporan operator tentang screenshot HP.** Screenshot tidak tersedia sebagai lampiran yang diperiksa langsung dalam audit ini. Angka 2 belum berhasil.

## Bukti pesan

SQLite `backend/.private/api-co-id-polling.sqlite` diperiksa dengan URI `mode=ro`. Payload terenkripsi hanya diklasifikasikan menjadi Halo, Paket, atau 2; nomor, key dan isi rahasia tidak ditampilkan. ID di bawah adalah prefix HMAC ID inbound lokal, bukan ID outbound provider. Semua waktu WIB tanggal 30 Oktober 2026.

| Pesan | ID HMAC lokal | Inbound | Tercatat polling | SENDING | PROVIDER_ACCEPTED | Bukti HP |
| --- | --- | --- | --- | --- | --- | --- |
| Halo | 4366a3a01622 | 20:38:49 | 20:39:04.290 PENDING | 20:39:04.293 | 20:39:08.739 | Operator melaporkan balasan sambutan; REAL_MESSAGE_PASS |
| Paket | 0efbf834678a | 20:39:22 | 20:39:24.984 PENDING | 20:39:24.987 | 20:39:26.957 | Operator melaporkan katalog diterima; REAL_MESSAGE_PASS |
| 2 | 94b1a0a81bca | 20:39:47 | 20:40:01.276 IGNORED | Tidak ada | Tidak ada | Belum ada bukti balasan |

Provider-received dibuktikan oleh pesan hasil polling yang tersimpan, bukan GET baru pada audit ini. Jalur sukses Halo/Paket memanggil `pilot_information()` sebelum `sender.send()`; tidak ada event CHATBOT_PROCESSED atau timestamp pemrosesan terpisah. PROVIDER_ACCEPTED bukan bukti delivery HP; bukti penerimaan HP berasal dari laporan operator secara terpisah. ID outbound provider tidak dipersist oleh implementasi sekarang, sehingga tidak dapat direkonstruksi dari ledger.

## Diagnosis angka 2

Whitelist COMMANDS pada `api_co_id_polling.py` hanya berisi halo/hai/hi/katalog/paket/bantuan/help. `tick()` menyimpan perintah lain sebagai IGNORED sebelum pengiriman. Angka 2 terbukti sudah terbaca setelah fence dan memiliki satu event IGNORED.

Ini bukan pesan terlewat oleh checkpoint, bukan budget habis/cooldown, dan bukan kegagalan API atau ambiguous send untuk pesan tersebut. Sesi belum kedaluwarsa saat pesan diterima. `bot.py:pilot_information()` sebenarnya mengenali nomor paket untuk detail informasional, tetapi tidak dipanggil karena whitelist polling. Whitelist tidak diubah dalam audit ini; scope pilot sebelumnya hanya perintah informasional teks.

## Jumlah, budget dan integritas

- Tiga inbound sesi tersimpan: dua PROVIDER_ACCEPTED dan satu IGNORED. Tiga pesan historis preflight sebelumnya tidak termasuk jumlah ini.
- Dua attempt outbound. Masing-masing hanya satu SENDING dan satu PROVIDER_ACCEPTED; tujuh event audit total. Tidak ada bukti pengiriman ganda pada store ini.
- Budget `attempts=2`: terpakai 2/3, tersisa satu secara numerik tetapi tidak dapat digunakan setelah izin kedaluwarsa. Tidak ada PENDING, SENDING atau UNKNOWN tersisa.
- Fence 20:32:28.562006 WIB; last successful read 20:43:26.055745 WIB. Prepared checkpoint lama tetap tersedia. HMAC primary key dan fingerprint tetap mendukung deduplikasi.
- SQLite `PRAGMA quick_check`: ok. Checkpoint, audit, antrean, key, deduplikasi dan STOP tidak diubah. Flag STOP tidak ditemukan pada metadata yang diperiksa; tidak diinisialisasi atau direset oleh audit.
- Batas bukti: store lokal tidak membuktikan tidak adanya pengiriman melalui sistem eksternal lain.

## Penutupan worker

Izin berakhir **21:01:33.988810 WIB**. Pemeriksaan Windows CIM berhasil dan tidak menemukan proses Python/Node dengan launcher `run_api_co_id`, `api_co_id_pilot` atau `api_co_id_polling`. Worker sudah berhenti ketika audit; tidak perlu menghentikan proses apa pun. Tidak ada aplikasi lain dihentikan.

Stdout terakhir ditulis 20:43:26 WIB; stderr kosong. Tidak ada catatan exit final yang menjelaskan berhentinya worker sebelum expiry. **Penyebab dan kehalusan shutdown historis tidak dapat dipastikan.** Ketiadaan proses tidak diklaim sebagai bukti exit normal. Status saat audit: worker tidak aktif dan izin sudah kedaluwarsa. Jangan restart dengan izin lama.

Webhook terakhir tercatat Disabled dalam preflight M8.5; audit ini tidak melakukan GET ulang atau perubahan provider. Tidak ada panggilan provider baru, pesan/retry, pembayaran LIVE, provisioning, perubahan website/DNS, commit atau push.

## Pengujian aktual

`python -m unittest discover -s tests -p test_api_co_id_polling.py -q`: **30 passed**, 0 failed, 1.396 detik, menggunakan fake transport dan store sementara. Percobaan awal memakai pytest tidak berjalan karena modul tersebut tidak terpasang; runner proyek yang benar adalah unittest. Tidak ada instalasi paket.

688 backend/PostgreSQL dan 68 provider PASS adalah baseline historis M8.5, bukan hasil pengulangan M8.6. Source aplikasi tidak berubah; perubahan hanya dokumentasi audit.

## Rekomendasi M8.7 — belum diimplementasikan

1. State percakapan persisten per identitas channel/pelanggan tervalidasi: MENU → CATALOG → PACKAGE_DETAIL → AWAITING_CONFIRMATION. Simpan versi katalog dan mapping nomor ke kode paket saat katalog ditampilkan.
2. Terima angka hanya pada state pemilihan; pilihan salah mendapat petunjuk. Batal membatalkan draft. Konfirmasi mengikat paket dan snapshot harga backend. Tetap voucher-only, tanpa username/password pelanggan atau renewal akun.
3. Gunakan message ID deduplication dan idempotency key persisten pada konfirmasi, dengan transaksi atomik melalui voucher_purchase existing, untuk mencegah order ganda.
4. Pisahkan katalog simulasi dan paket yang dapat dijual melalui capability server-side. Pembelian channel nyata tetap diblokir; pengujian transaksi dan provisioning tetap MOCK sampai izin berikutnya.
5. Tambahkan audit chatbot processing, ID outbound provider yang aman, alasan IGNORED dan exit reason. Bedakan acceptance, delivery receipt resmi, serta konfirmasi operator. Jangan simpan token atau kode voucher pada audit.
6. Uji restart state, angka salah, perubahan katalog, pembatalan, konfirmasi paralel, replay, expiry, budget, STOP dan ambiguous send dengan fake transport. Pilot nyata baru memerlukan izin sesi baru; jangan retry sesi yang ditutup ini.

## M8.8 — implementasi offline (catatan lanjutan)

**Status M8.8: PARTIAL.** Menu dan worker reliability PASS_OFFLINE; verifikasi regresi PostgreSQL belum dapat diselesaikan karena layanan development tidak tersedia. Bukan PRODUCTION_READY, bukan REAL_MESSAGE_PASS baru.

Hasil historis di atas tetap PARTIAL; Halo/Paket adalah bukti sesi lama, bukan bukti LIVE untuk kode M8.8. Instruksi menyebut baseline M8.7, sedangkan laporan yang tersedia berjudul M8.6; tidak ada hasil milestone yang direkayasa atau dinomori ulang.

### Implementasi

- Root cause tetap whitelist polling yang mengecualikan angka. Ditambahkan scope opt-in `menu`, tanpa mengubah scope `halo` default atau `all` legacy.
- Katalog → angka → detail informasional memakai mapping kode paket tersimpan, context terenkripsi TTL 10 menit, validasi pilihan, navigasi Menu/Kembali/Batal dan isolasi penerima. Tidak meminta username/password, tidak membuat order dan tidak mengartikan angka sebagai konfirmasi transaksi.
- State dan claim outbound atomik dengan audit trigger. Duplikat inbound tetap satu event, konflik fingerprint ditolak, STOP/budget tidak direset. ID outbound baru disimpan terenkripsi; tidak ada backfill ID historis.
- Lifecycle persisten mencatat startup, status running, alasan shutdown/timeout, expiry dan kegagalan aman. Ctrl+C/stop-file memberi shutdown kooperatif; hard kill tetap dapat kehilangan event akhir. Error startup sebelum store dibuka hanya dicatat pada stdout/stderr.
- Retry terbatas hanya pembacaan GET: dua retry setelah gagal, backoff; POST/ambiguous send tidak diulang. Checkpoint gagal baca tetap tidak maju. Lock antarproses lokal dipertahankan; tidak ada klaim koordinasi lintas host.

Detail kebijakan routing dan pengoperasian tersedia pada bagian M8.8 di [dokumen pilot](API_CO_ID_POLLING_LIVE_PILOT.md).

### File berubah

1. `backend/app/integrations/whatsapp/api_co_id_polling.py`
2. `backend/scripts/run_api_co_id_polling.py`
3. `backend/tests/test_api_co_id_menu.py` (baru)
4. `docs/API_CO_ID_POLLING_LIVE_PILOT.md`
5. `docs/API_CO_ID_LIVE_PILOT_RESULT.md`

Tidak ada dependency baru, migrasi PostgreSQL, perubahan frontend atau konfigurasi privat. Encoding catatan penutupan existing dinormalisasi menjadi UTF-8 agar dokumen dapat dibaca/dipatch; isi riwayat dipertahankan.

### Bukti validasi M8.8

- Regresi backend final: **648 tests ditemukan, 441 passed, 0 failed, 207 skipped**, 208.008 detik, exit 0. Log lokal ignored: `backend/test-output/m88-final-offline-regression.log`. Tes yang dilewati membutuhkan PostgreSQL/infrastruktur terisolasi yang tidak tersedia; hasil ini bukan 648 passed dan bukan bukti pengujian PostgreSQL berhasil. Mencakup regresi runnable Midtrans, DOKU, bot/voucher dan Ruijie mock. Suite provider di bawah merupakan subset, tidak ditambahkan ke jumlah ini.

- Suite API.CO.ID final: **92 tests, 0 failed, 0 skipped**, 25.078 detik. Meliputi baseline polling, webhook/standby/HTTPS dan menu/lifecycle baru. Semua menggunakan fake HTTP transport dan store sementara; test rehearsal menolak konstruksi socket HTTP nyata.
- Rehearsal subprocess CLI dengan file env sementara dan fake key: izin expired menghasilkan exit 1, STARTING → FAILED/POLLING_APPROVAL_EXPIRED, tanpa READY atau aktivasi worker. Tidak menggunakan konfigurasi/consent pilot lama.
- Syntax/AST tiga file Python berubah: PASS. Tidak tersedia konfigurasi lint/typecheck Python pada repository yang diaudit; AST bukan pengganti typechecker. Frontend tidak berubah sehingga build/typecheck frontend tidak dijalankan ulang.
- Scan final nilai SecretStr konfigurasi privat (panjang minimal 12 karakter) terhadap kelima file source/test/dokumentasi berubah: **0 kecocokan**. Ini pemeriksaan terbatas, bukan jaminan pemindaian semua jenis secret. Fixture test secara eksplisit offline.
- Pemeriksaan CIM: tidak ada launcher worker/HTTPS API.CO.ID aktif akibat pekerjaan ini. Tidak ada GET/POST provider nyata pada M8.8.
- Store pilot existing terakhir dimodifikasi 20:43:26 WIB, sebelum M8.8; checkpoint/antrean pilot tidak dibuka melalui konstruktor yang memutasi store dalam pengujian ini.
- `git status` tidak tersedia karena workspace utama bukan Git repository. Tidak dilakukan git init; audit perubahan memakai daftar file eksplisit dan pembacaan source.
- Regresi PostgreSQL dicoba, tetapi koneksi lokal timeout bahkan setelah pemeriksaan di luar sandbox. Docker Engine pipe tidak tersedia. Runner yang tertahan dihentikan; tidak ada keberhasilan PostgreSQL diklaim. Tidak mengaktifkan Docker atau mengubah database layanan secara otomatis.
- Warning existing: deprecation Starlette/httpx dan Pydantic enum serialization. Keduanya tidak menyebabkan kegagalan tes; dependency tidak diubah pada milestone ini.

### Audit kompatibilitas bisnis dan batasan

Katalog enam paket existing dan dua profil multi-perangkat simulasi tetap berasal dari katalog backend, termasuk label mock-only. Harga tidak diubah. Channel nyata tetap informasional. Pembelian voucher, inventory, delivery dan riwayat simulator existing tidak dibangun ulang. Perpanjangan akun bukan jalur bisnis voucher-only dan tidak ditambahkan. Sisa kuota, masa berlaku dan perangkat Ruijie nyata tidak diklaim tersedia oleh router ini. Reminder/pengiriman nyata serta administrasi sensitif tetap memerlukan izin/otorisasi terpisah.

Midtrans, DOKU, adapter Ruijie, dashboard, website/DNS dan Coexistence tidak diubah. Tidak ada pembayaran, voucher aktif, pengiriman WhatsApp baru, consent baru yang direkayasa, commit/push atau deployment.

### Langkah minimum berikutnya

Selesaikan regresi PostgreSQL terisolasi setelah Docker/database development tersedia. Review scope menu sebelum meminta consent dan approval sesi baru berumur pendek. Jalankan fake rehearsal terlebih dahulu, kemudian hanya bila disetujui lakukan Halo → Paket → angka pada satu nomor allowlist, dengan budget yang mencukupi dan konfirmasi penerimaan HP terpisah dari provider acceptance. Tidak ada klaim PRODUCTION_READY atau REAL_MESSAGE_PASS baru pada M8.8.

## Real bot connection recovery — 30 Oktober 2026, 23:02 WIB

**Status: READ_ONLY_PREFLIGHT_PASS / LIVE_PENDING_OPERATOR_APPROVAL.** Bukan REAL_MESSAGE_PASS baru. Bagian hasil sebelumnya tetap historis.

### Penyebab tidak membalas

Proses yang ditemukan adalah satu launcher DEMO dengan dua PID parent/child, bukan worker API.CO.ID. Konfigurasi privat tetap api_co_id_mode=MOCK dan polling_mode=OFF, tanpa approval/consent/expiry sesi aktif. Webhook provider yang cocok tetap Disabled. Pilot lama berakhir21:01:33 WIB. Karena tidak ada consumer/sender nyata yang diizinkan, pesan masuk ke provider tidak diteruskan otomatis ke bot. Ini bukan bukti nomor disconnected atau credential salah. DEMO sengaja terpisah; tidak ada perubahan flag global agar DEMO menjadi LIVE.

### GET resmi dan identitas

- GET `/api/v1/public/phone-numbers`: HTTP200, tepat satu record cocok dengan ID konfigurasi dan nomor sender; status aktual connected, primary=true. Fingerprint SHA256 record ID:04499d675403. Sender disamarkan628***4667; penguji allowlist628***4660; keduanya berbeda.
- Metadata aktual verified_name=`yyyy`, business_name=null, quality_rating tidak diberikan. Ini bukan klaim nama akun legal BiConnect atau identitas pemilik provider terverifikasi. Operator perlu mencocokkan metadata tersebut dengan akun yang dimaksud; tidak ada rename/perubahan provider dilakukan.
- GET `/api/v1/public/webhooks`: HTTP200; satu BiConnect-FastAPI-Webhook cocok, message.received/whatsapp, is_active=false. Tidak diaktifkan.
- GET inbound scoped nomor penguji: HTTP200, sembilan pesan, has_more=false, customer/sender ID cocok lewat validasi Reader. Halo terbaru pukul22:59:19 WIB; pesan lain tidak relevan tidak diungkap. Tidak memakai filter conversation channel=whatsapp yang sebelumnya500. Tidak ada auth/timeout error pada GET kali ini. Hak POST/pengiriman baru belum dibuktikan oleh keberhasilan GET.
- Pemeriksaan ini hanya GET, tidak membangun sender, tidak mengubah checkpoint atau menyimpan ulang pesan provider. Endpoint dirujuk dari [akun resmi](https://docs.api.co.id/chat-api/account/) dan [webhook resmi](https://docs.api.co.id/chat-api/webhooks/).

### Checkpoint dan koreksi budget minimal

Store asli tetap attempts=2, dua PROVIDER_ACCEPTED historis dan satu IGNORED. Fence20:32:28 WIB, last successful read20:43:26 WIB. STOP tidak direset dan tidak ada SENDING/UNKNOWN. Store asli masih tiga tabel lama; percakapan menu M8.8 belum dimulai di sesi nyata. Pesan baru di provider belum diproses oleh worker lokal. Halo diperbolehkan whitelist lama; angka memerlukan scope menu baru dan katalog aktif, bukan membuka semua input.

Ditemukan budget lama dihitung lifetime, menyisakan satu attempt sehingga tidak cukup untuk tiga balasan sesi baru. Perbaikan offline menambahkan metadata budget per approval hash saat arm dengan **izin baru yang sah**, tanpa mereset penghitung lifetime, deduplication, STOP, event lama atau audit. Budget legacy dicatat saat transisi; pemakaian permit lama setelah berpindah permit ditolak. Restart izin yang sama mempertahankan pemakaian dan tetap dibatasi tiga. Counter baru tidak dibuat dalam store asli oleh preflight ini; belum ada izin baru atau arming nyata. Cooldown, fence baru dan larangan retry ambiguous send tetap berlaku.

File source diubah: api_co_id_polling.py dan test_api_co_id_menu.py. Dokumentasi result/polling diperbarui. Suite offline final API.CO.ID: **93 passed, 0 failed, 0 skipped**,24.983 detik; termasuk sesi baru, pemakaian lifetime tetap tersimpan, restart budget dan permit replay. Pemeriksaan syntax dan kecocokan nilai secret privat pada source berubah: PASS/0 match. Tidak ada migrasi database atau perubahan pembayaran/Ruijie/DEMO.

### Proposal sesi — belum disetujui atau diaktifkan

Usulan: satu nomor628***4660 yang pemilik/consent-nya dikonfirmasi lagi, maksimal30menit dari aktivasi sebenarnya, maksimal3 balasan informasi untuk Halo → Paket → angka → detail. Tanpa pesan proaktif, pembayaran atau provisioning. Nomor lain tetap ditolak. Operator harus mengonfirmasi akun/sender yang cocok dan consent sesi baru; informasi lama bukan izin baru.

Sebelum startup setelah izin, siapkan referensi persetujuan nyata dan expiry baru melalui environment proses privat; jangan menempelkan secret ke chat atau mengubah profil DEMO. Periksa worker/lock, STOP, UNKNOWN dan budget ulang. Scope `menu` diperlukan. Fence baru dibuat saat arm sehingga sembilan pesan sebelum aktivasi tidak dibalas; penguji harus mengirim Halo **setelah READY**. Deduplikasi tetap memakai store existing. Jangan menganggap pesan Halo22:59 akan diputar ulang.

Launcher yang dipersiapkan, **bukan dijalankan oleh audit ini**, setelah konfigurasi sesi sah tersedia:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_polling.py --worker --watch --approve-send --commands menu --interval 15 --run-seconds 1800 --stop-file .\backend\.private\api-co-id-recovery.stop
```

Jangan menggunakan stop-file yang sudah ada atau menghapus STOP historis. Untuk sesi baru operator memilih marker baru yang belum ada; path contoh harus diperiksa sebelum aktivasi. Ctrl+C atau membuat marker yang dipilih meminta penghentian kooperatif, tanpa mematikan DEMO. Worker juga berhenti saat expiry/budget tercapai. Tidak ada READY_TO_RECEIVE_HALO sebelum persetujuan dan startup aktual. Penerimaan HP memerlukan konfirmasi operator terpisah dari PROVIDER_ACCEPTED.

## Approved recovery session — 30 Oktober 2026, 23:08 WIB

**READY_TO_RECEIVE_HALO**, belum REAL_MESSAGE_PASS baru.

Persetujuan aktual diterima melalui jawaban atas call_e606abfb7e944e97bbfbda8af57c7ae8: **“Setuju; nomor penguji milik saya dan saya memberi consent sesi ini.”** Pertanyaan mencakup konfirmasi identitas provider/sender, satu nomor penguji, maksimal30menit/3balasan Halo → Paket → angka/detail, tanpa proaktif, pembayaran atau Ruijie LIVE. Tidak ada persetujuan dari pihak lain yang diasumsikan.

Referensi privat: backend/.private/polling-recovery-approval-633815eb19f34e769de66cda055e250c.json, bagian operator_approval dan recipient_consent. Ini catatan lokal persetujuan percakapan nyata, bukan ID persetujuan vendor. Scope penerima disimpan HMAC, bukan nomor lengkap.

Preflight baru mengonfirmasi GET phone-numbers200, sender cocok/connected, webhook tetap Disabled, sembilan inbound historis terverifikasi, tidak ada lease sender aktif, tidak ada worker API.CO.ID lain, worker lock tersedia, STOP clear dan tidak ada SENDING/UNKNOWN. DEMO existing dipertahankan. Tidak ada pesan proaktif.

Worker sungguhan diluncurkan hidden dan terpisah dari sesi shell, PID21784 → interpreter6864 (satu rantai parent-child, bukan dua worker), interval15detik, scope menu, durasi maksimal1800detik. Environment PILOT/referensi/expiry hanya diwariskan ke child; environment parent dipulihkan dan backend/.env/profil DEMO tidak diubah. Log aman mencatat READY_TO_RECEIVE_HALO, STARTING dan RUNNING/AUTHORIZED; stderr kosong pada verifikasi.

- Expiry aktual **30 Oktober 2026 23:38:07.005261 WIB**, kurang dari30menit sejak arming.
- Fence baru **23:08:28.965141 WIB**. Last successful read awal23:08:29.386343 WIB.
- Counter lifetime tetap2, budget sesi baru0/3, STOP=false, tidak ada event sesi baru pada readiness check. Sembilan pesan sebelum fence tidak dibalas.
- Kondisi sesi, cooldown, deduplikasi dan izin diperiksa sebelum setiap dispatch. Tiga attempt mengakhiri worker dengan BUDGET_EXHAUSTED; expiry/stop-file juga menghentikan. Hasil ambigu tetap ditahan tanpa retry.

Penguji kini boleh mengirim **Halo baru**, menunggu balasan, lalu **Paket**, kemudian angka katalog yang sesuai. Tiga langkah itu memakai maksimal tiga balasan. Setelahnya, konfirmasi penerimaan HP diperlukan; provider acceptance saja tidak menjadi bukti delivered.

Hentikan sesi ini saja melalui marker berikut, tanpa menghentikan DEMO:

```powershell
New-Item -ItemType File -Path .\backend\.private\polling-recovery-633815eb19f34e769de66cda055e250c.stop
```

Periksa log polling-recovery-633815eb19f34e769de66cda055e250c.out.log dan .err.log di direktori privat serta polling_lifecycle untuk status akhir. Log tidak memuat secret. Tidak ada restart otomatis; izin lama atau sesi ini tidak boleh didaur ulang setelah selesai. Status RUNNING adalah bukti saat readiness check, bukan janji monitoring terus-menerus oleh chat ini.

## M8.9 — explicitly authorized single live pilot

Operator explicitly requested a new M8.9 session: at most30minutes, three outbound attempts, existing single allowlisted owner phone, sender unchanged, scope menu, no proactive/history replies and no ambiguous retry. Recipient ownership/session consent from call_e606abfb7e944e97bbfbda8af57c7ae8 is reaffirmed by this request. No additional permission was requested.

The preceding recovery session was still running with zero new inbound/outbound. Before starting M8.9 it was stopped cooperatively through its own marker: STOPPING/STOPPED, reason STOP_REQUESTED. Its two-process parent/child chain exited; its unused budget/audit were retained. There were no overlapping workers or combined outbound budgets.

Fresh M8.9 GET preflight passed: sender ID/number matches, approved verified_name yyyy and connected status match, webhook remains Disabled, nine messages historical, one allowlisted recipient, no active sender lease, STOP clear, no SENDING/UNKNOWN and worker lock available. No provider settings were changed. Credentials stayed private and DEMO remained separate.

Actual worker started **30 October 2026 23:27:07.737219 WIB**, fence **23:27:07.729066 WIB**, expiry **23:56:54.488337 WIB** (less than30minutes from worker start). Single worker parent PID32544 → interpreter41424. Scope menu, interval15seconds, max1800seconds and three-attempt gate. Approval expiry starts from the private approval record created13seconds before arming, so the bound is conservative.

Private approval reference and safe stdout/stderr paths are recorded in backend/.private/m89-current.json and m89-process.json; source is the actual current M8.9 user request, not a fabricated vendor authorization. Environment overlays only the new worker process; root configuration, old encryption keys and DEMO profile were not overwritten.

At initial readiness the session had0attempts, no new events, and lifecycle RUNNING/AUTHORIZED. Historic Halo22:59:19 and all other pre-fence messages are excluded. Operator replied to call_1037ca77566a44ce98c290c8015a3de7: “Belum mengirim; saya akan menguji sekarang.” This is intent to test, not proof of phone receipt. Outcome will be recorded separately after audit and operator confirmation; no new REAL_MESSAGE_PASS is asserted by readiness.

### M8.9 final result — REAL_MESSAGE_PASS

The operator subsequently answered call_5e4bf9d7450e4db880fa869064ff5ab5: **“Ya, ketiga balasan diterima dan isinya sesuai.”** The question explicitly identified Halo menu, Paket catalog and 14HARI_50GB detail after2. This is direct operator phone-receipt confirmation, not inferred from HTTP success and not a claim that an attached screenshot was independently inspected.

| Item | Actual result |
| --- | --- |
| Overall | REAL_MESSAGE_PASS for all three authorized informational interactions |
| Start | 30 October2026 23:27:07.737219 WIB |
| End | 30 October2026 23:29:34.064995 WIB |
| Sender / test recipient | Verified configured sender628***4667 / single allowlist628***4660 |
| New inbound | 3: halo, paket, 2 |
| Outbound attempts / accepted | 3 / 3; budget3of3 |
| Errors / ambiguous outcomes | None in this M8.9 session; no SENDING/UNKNOWN outstanding |
| Final worker | STOPPED, BUDGET_EXHAUSTED; parent32544 and interpreter41424 absent at process check |
| Last successful read | 23:29:32.301021 WIB |
| Last context | Catalog option2=14HARI_50GB; context expiry23:39:32.303917 WIB; no purchase/transaction initiated |
| Lifetime attempts | 5=two historic accepted attempts plus three M8.9; preceding unused recovery session used0 |

All timestamps below are WIB on30October2026. Inbound identifiers are HMAC prefixes and outbound identifiers SHA256 prefixes; actual outbound IDs remain encrypted in polling_receipts, bound to the corresponding inbound event. Hashes are intentionally labeled and not represented as raw vendor IDs.

| Command | Inbound ID HMAC | Inbound time | Persisted/processing PENDING | Outbound SENDING | PROVIDER_ACCEPTED | Outbound ID hash | Provider GET status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Halo | 358b4e222454 | 23:28:47 | 23:28:55.999 | 23:28:56.003 | 23:29:00.355 | 5d657a1f081c | READ |
| Paket | 04466c105b39 | 23:29:06 | 23:29:15.677 | 23:29:15.680 | 23:29:16.751 | 200e539f2cf1 | DELIVERED |
| 2 | ab093dcc2161 | 23:29:19 | 23:29:32.300 | 23:29:32.304 | 23:29:34.057 | 83ef8509c246 | READ |

Routing/state preparation precedes SENDING within the same transaction; there is no separate CHATBOT_PROCESSED timestamp. Numeric detail used the persisted active catalog mapping; option2 resolved14HARI_50GB, with backend catalog priceRp65.000. Operator confirmed corresponding content. Catalog codes/state are encrypted at rest and were not exposed as customer credentials.

After worker stop, one official GET `/api/v1/public/conversations/{allowlisted-phone}/messages?direction=outbound&limit=200` returned200 with has_more=false. Exact matching against each encrypted outbound identifier found one provider message record per reply, with statuses READ/DELIVERED/READ as shown. Phone and WhatsApp sender ID scope were checked; unrelated content was discarded. This GET does not mark any message read or send another reply. Contract: [official conversation history](https://docs.api.co.id/chat-api/conversations/).

Local audit shows exactly one PENDING→SENDING→PROVIDER_ACCEPTED chain for each of three distinct inbound IDs, three distinct outbound IDs and nine status-audit events. All inbound events are after the new fence. No historical reply, repeated attempt, automatic retry, budget overrun or duplicated local dispatch was observed. Three provider records matched exactly; this is scoped evidence for this session, not a claim about other independent external senders.

Worker automatically logged STOPPING/BUDGET_EXHAUSTED at23:29:34.061650 and STOPPED/BUDGET_EXHAUSTED at23:29:34.064995, then both process IDs exited. Expiry23:56:54 was not reached because the budget ended the session earlier. There is no always-on worker, automatic restart or authorization for a second pilot. Checkpoint, audit, lifetime/per-permit counters, context, keys and old events were retained. STOP flag was not reset; shutdown here was budget-driven.

No application code changed during M8.9; the existing93-case offline provider suite was the preflight baseline, not rerun or relabeled as live evidence. Only private actual authorization/session/provider-audit records and existing pilot documentation were written. Webhook, DEMO, DNS/site, Midtrans/DOKU, Ruijie, production database and gateway were not changed. No financial transaction, provisioning or proactive WhatsApp message occurred.

Recommended next operation: review these three accepted/delivery/phone confirmations before separately designing/authorizing always-on supervision, operational recipient consent, budgets, alerting and reconciliation. This single successful informational pilot does not activate sales/payment/provisioning or demonstrate production readiness. Any further live session needs new explicit authorization.

## M9 readiness update — 31 October 2026

The [M9 eight-package conversation implementation](M9_COMPLETE_WHATSAPP_AUTOMATION.md) is OFFLINE VERIFIED in BICONNECT_DEMO. All eight packages can be ordered/paid/fulfilled with MOCK providers; the two multi-device profiles retain null real mappings and MOCK/BLOCKED labels. The successful M8.9 catalog ordering, including choice2=14HARI_50GB, is preserved.

At00:45:43 WIB fresh GET-only API.CO.ID preflight returned200 for sender/account, disabled webhook and scoped inbound (12 messages, complete page). Sender matched/connected, root modeMOCK and pollingOFF, previous workerSTOPPED/BUDGET_EXHAUSTED, no ambiguity, lifetime attempts5. No new permission, worker or WhatsApp message was created by M9. Its DEMO conversation intents/order/voucher flows must not be assumed enabled on the informational real-channel pilot router. Any real full-conversation pilot/continuous operation needs new scoped authorization and approved provider/payment/network capabilities; M8.9 consent is not reused.
