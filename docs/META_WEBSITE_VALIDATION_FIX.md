# META WEBSITE VALIDATION FIX — BiConnect

Tanggal: 29 Oktober 2026 (Asia/Jakarta). Verdict: **LOCAL_FIX_READY**. Meta Sharing Debugger dan api.co.id Embedded Signup: **NOT_VERIFIED**.

## A. ROOT CAUSE ANALYSIS

Repository yang diperiksa dan diubah adalah `C:\Users\CYBORG\biconnect-web-publish`, dengan origin `https://github.com/sandimorea953-ops/biconnect-web.git`. Working tree awal bersih. Folder ini berbeda dari backend dan salinan `BiConnect/public-web`; source backend dan salinan frontend tersebut tidak disinkronkan oleh tugas ini.

**Terbukti melalui pengujian:**

- Klien audit beridentitas jujur `BiConnectWebsiteAudit/1.0 (+https://biconnect.click)` memperoleh HTTP200 untuk GET dan HEAD pada tujuh URL penting di kedua domain:28 respons berhasil. Tidak memakai User-Agent Facebook/Meta palsu.
- Klien Python `urllib` dengan identitas default aslinya memperoleh **HTTP403, Cloudflare error1010** pada kedua domain. Pemblokiran kelas klien otomatis tertentu pada platform benar-benar teramati. CF-Ray disimpan dalam bukti lokal yang diabaikan Git; body error yang mungkin memuat IP tidak disimpan.
- HTTP403 yang dilaporkan dari Meta adalah informasi operator. Request Meta asli belum dijalankan/diperiksa melalui akun Meta, sehingga **penyebab spesifik 403 Meta belum terbukti**. Hasil urllib bukan bukti keberhasilan atau kegagalan crawler Meta sebenarnya.
- Tidak ditemukan Pages Functions, middleware, atau aturan source yang menghasilkan403. Security headers tidak melarang indexing. Robots produksi yang sudah diperbaiki tetap `Allow: /`; masalah tersebut tidak diulang sebagai temuan baru.
- Build lokal tanpa origin memang menghasilkan noindex/robots terblokir sesuai desain preview. Kekurangan yang ditutup adalah belum adanya jalur build publik yang menolak konfigurasi origin salah sebelum rilis dan memvalidasi keseluruhan output.
- Halaman404 sebelumnya mempunyai canonical menuju `/404`. Canonical itu dihapus dari404; gambar OG tetap absolut bila origin tersedia. Ini perbaikan metadata404, **bukan klaim penyelesaian error1010**.

**Belum terverifikasi:** entitlement/konfigurasi akun Cloudflare, keputusan policy Meta, cache debugger, request/routing dari jaringan Meta, dan diagnosis internal api.co.id. Status DNS Active, Bot Fight Mode off, Preview Access off, serta Security Events kosong berasal dari operator; tidak ada login/API control-plane Cloudflare yang dilakukan untuk mengonfirmasinya.

## B. FILES MODIFIED

Path berikut relatif terhadap repository website:

| File | Alasan |
|---|---|
| `src/prerender.tsx` | Fail-fast bila placeholder HTML/meta hilang; canonical404 dihapus; OG image tetap absolut untuk origin terkonfigurasi |
| `scripts/build-public.mjs` | Guard origin resmi sebelum build; tidak mencetak nilai konfigurasi salah |
| `scripts/check-prerender.mjs` | Validasi tujuh halaman,404, metadata, robots, sitemap, aset, PNG dan headers; mendukung preview serta origin staging dari environment |
| `package.json` | Perintah build publik beserta validasi otomatis, pemeriksaan prerender, Workers lokal dan tesnya |
| `package-lock.json` | Dependency development Wrangler resmi dikunci ke4.155.0 |
| `unit/public-build.test.mjs` | Pengujian origin benar, origin kosong, host/path/query/credential yang ditolak |
| `tests/crawler.spec.ts` | Browser tanpa JavaScript untuk HTML/meta dan404 |
| `tests/assets-headers.spec.ts` | Runtime Workers: CSP, MIME, GET/HEAD, robots, redirect dan404 |
| `playwright.config.ts` | Pisahkan tes header khusus Workers dari preview Vite |
| `playwright.assets.config.ts` | Jalankan workerd/Wrangler lokal untuk desktop, mobile dan tablet |
| `wrangler.assets.jsonc` | Kandidat assets-only terisolasi; tidak memiliki route produksi/account/database binding |
| `.gitignore` | Abaikan `.wrangler`, `.dev.vars` dan bukti lokal `.audit` |
| `eslint.config.js` | Abaikan cache/tool output; source tetap diperiksa |
| `README.md` | Perintah build/test, batas kandidat dan prasyarat operator |
| `docs/META_WEBSITE_VALIDATION_FIX.md` | Laporan ini |

`public/_headers` **identik dengan HEAD sebelum perubahan**, dengan normalisasi line ending saja saat membandingkan. Tidak ada CSP yang dilemahkan. Desain, isi usaha, katalog/harga, kontak WhatsApp, payment dan provisioning tidak diubah. Tidak ada `.env` privat yang disalin atau diubah.

## C. BUILD & TEST RESULTS

| Pemeriksaan | Hasil aktual |
|---|---|
| TypeScript | PASS |
| ESLint | PASS |
| Unit | **7 passed**,0 failed/skipped |
| Build Vite + SSR prerender preview | PASS; safeguard noindex preview dipertahankan |
| Validasi output preview | PASS |
| Regresi browser Vite preview | **51 passed**,0 failed/skipped, desktop/mobile/tablet |
| Build publik dengan origin resmi | PASS; otomatis menjalankan validator prerender |
| Metadata/robots/sitemap/OG/asset/404 | PASS untuk7 halaman +404 |
| Runtime Workers lokal | **9 passed**,0 failed/skipped, termasuk browser tanpa JavaScript dan HTTP headers |
| Katalog dan bundle | PASS |
| npm audit setelah penambahan Wrangler | **0 advisori** |
| Pola secret pada file source berubah | Tidak ada temuan pola secret nyata; fixture URL negatif bersifat sintetis |
| Git whitespace check | PASS; peringatan CRLF dari Git bukan kegagalan build |

Validasi awal yang terlalu mengharuskan elemen `<section>` diperbaiki agar menerima konten legal yang sah di `<main>`. Assertion judul browser menggunakan `toHaveTitle`, bukan pencocokan teks pada elemen head yang disembunyikan oleh mekanisme locator. Pemeriksaan tersebut tidak diturunkan untuk mengabaikan HTML kosong: H1, main, metadata dan isi tanpa JavaScript tetap wajib.

Log pengujian mula-mula berada di folder yang dibersihkan Playwright; hanya proses tes sementara milik tugas ini yang dihentikan dan runner dipindahkan ke `.audit/meta-validation`. Tidak ada server aplikasi pengguna yang dihentikan. Pengujian final dijalankan ulang dengan log terpisah. Source/aplikasi bukan penyebab kendala runner tersebut.

Build publik final yang otomatis menjalankan validator menghasilkan aset identik dengan build publik yang diuji browser. Pengujian tidak memakai kredensial Cloudflare, token Meta, database atau backend internal.

Bukti lokal yang sengaja tidak masuk Git: `.audit/meta-validation/final-checks.json`, `last-checks.json`, `dependency-audit.json`, `external-http.json`, `live-og-images.json`, `source-audit.json` dan log per langkah.

## D. HTTP & CRAWLER READINESS

Hasil berikut berasal dari klien audit yang mengidentifikasi dirinya sendiri, bukan Meta. Angka adalah status akhir setelah redirect terbatas; tidak ditemukan loop/TLS error dari runner ini.

| Route | biconnect.click GET/HEAD | biconnect-web.pages.dev GET/HEAD |
|---|---|---|
| `/` |200 /200|200 /200|
| `/robots.txt` |200 /200|200 /200|
| `/sitemap.xml` |200 /200|200 /200|
| `/og-cover.png` |200 /200|200 /200|
| `/kontak` |200 /200|200 /200|
| `/kebijakan-privasi` |200 /200|200 /200|
| `/syarat-ketentuan` |200 /200|200 /200|

Kedua gambar live adalah PNG1200×630 dengan Content-Type `image/png`. Halaman penting mempunyai HTML prerender yang terbaca tanpa JavaScript. Canonical/OG URL dan OG image pada build publik memakai `https://biconnect.click`; sitemap memakai origin yang sama. Robots produksi mengizinkan publik. Tidak ada X-Robots-Tag noindex untuk halaman utama pada pengamatan ini.

Kontrol Python urllib default: **403/1010 pada kedua hostname**. Hasil ini berbeda dari klien audit200 dan dicatat secara terpisah. Nilai tersebut tidak boleh diganti dengan pernyataan “Meta mendapat200”. Kebijakan privasi dan syarat layanan tersedia, tetapi penetapan isi legal/draft sebagai kebijakan usaha final tetap memerlukan review pemilik; tugas ini tidak mengarang legalitas.

## E. CLOUDFLARE PAGES ASSESSMENT

[Dokumentasi resmi error1010](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/error-1010/) menjelaskan bahwa pemeriksaan bawaan juga berlaku pada Pages/custom domain Pages dan workers.dev. Pemblokiran tersebut dapat tetap terjadi meski pengaturan zona menonaktifkan/mengecualikan BIC, serta tidak tercatat di Security Events zona. Artikel tersebut juga menjelaskan keterbatasan penonaktifan pada hostname terkelola.

Gejala dan kontrol1010 BiConnect konsisten dengan batasan platform yang didokumentasikan itu. Namun korelasi request Meta memerlukan bukti request Meta sebenarnya. Source statis tidak dapat mengubah respons pemblokiran yang terjadi sebelum aset aplikasi disajikan. Tidak dibuat rule WAF berdasarkan tebakan, penyamaran crawler, atau penonaktifan keamanan menyeluruh. [Pages known issues](https://developers.cloudflare.com/pages/platform/known-issues/) juga diperiksa; rujukan rinci BIC yang digunakan adalah artikel1010.

## F. WORKERS ALTERNATIVE

Kandidat lokal menggunakan build yang sama, tanpa desain ulang, Worker script, database, payment, bot atau backend binding:

- Nama kandidat `biconnect-web-assets-candidate`; konfigurasi eksplisit `wrangler.assets.jsonc`, bukan konfigurasi Pages default.
- `assets.directory=./dist`, `html_handling=auto-trailing-slash`, `not_found_handling=404-page`.
- `workers_dev=false`, `preview_urls=false`, tanpa routes/account ID. Tidak ada endpoint publik baru dibuat.
- `_headers` existing diterapkan langsung oleh sistem Static Assets dan diverifikasi pada runtime lokal.
- Tidak ada VPS/domain dibeli, deployment dilakukan, atau perubahan paket/billing Cloudflare dibuat. Kelayakan plan/kuota untuk deployment kelak tetap perlu diperiksa operator.

Dasar resmi: [Static Assets](https://developers.cloudflare.com/workers/static-assets/), [HTML handling](https://developers.cloudflare.com/workers/static-assets/routing/advanced/html-handling/), dan [headers](https://developers.cloudflare.com/workers/static-assets/headers/). `404-page` sengaja dipilih agar URL tidak dikenal tidak diklaim sebagai200 SPA.

Uji lokal setelah build publik:

```powershell
$env:VITE_SITE_URL = 'https://biconnect.click'
npm.cmd run build:public
npm.cmd run test:assets
```

Untuk inspeksi manual gunakan `npm.cmd run dev:assets`, hanya pada `http://127.0.0.1:4189`, kemudian Ctrl+C. Tidak ada deploy/login tersembunyi di script tersebut.

Hostname staging yang dikendalikan operator belum tersedia/diizinkan dalam tugas ini, sehingga external staging **BLOCKED_EXTERNAL**. Workers.dev bukan asumsi solusi karena pemeriksaan bawaan juga didokumentasikan di sana. Workers pada custom domain kandidat belum diuji eksternal dan **belum terbukti menyelesaikan Meta**.

Untuk mengisolasi pengujian Meta di staging kelak, canonical, OG URL, OG image dan sitemap harus menggunakan hostname staging aktual yang disetujui, bukan tetap menunjuk Pages produksi yang mungkin diblokir. Set `VITE_SITE_URL` ke origin staging itu lalu gunakan `npm run build` dan `npm run check:prerender` dengan environment yang sama. Validator/runtime test menerima expected origin tersebut. `build:public` sengaja hanya menerima origin resmi produksi; tidak diubah untuk mengarang hostname staging. Jangan mencampurkan artefak staging dengan rilis produksi.

## G. DEPLOYMENT ACTIONS

**Belum ada commit, push, deployment, DNS update atau migrasi domain.** Operator perlu:

1. Review perubahan website dan kebijakan usaha yang masih draft. Berikan persetujuan terpisah sebelum push/deployment karena Git integration dapat otomatis membangun main.
2. Pertahankan nilai Production `VITE_SITE_URL=https://biconnect.click` yang sudah benar. Untuk rilis publik pilih `npm run build:public`, output `dist`, Node yang kompatibel (lingkungan tes Node24). Preview tanpa origin tetap menggunakan jalur preview; review pengaturan build per branch sesuai [panduan Cloudflare](https://developers.cloudflare.com/pages/how-to/build-commands-branches/).
3. Setelah rilis yang disetujui, jalankan ulang GET/HEAD, metadata, robots, sitemap dan gambar. Source perbaikan lokal belum dianggap berada di website live.
4. Jika perlu kandidat Workers, operator terlebih dahulu memberikan hostname staging existing yang dikendalikan, akses akun dan persetujuan deployment serta memastikan plan/kuota tidak menimbulkan biaya tanpa izin. Konfigurasikan binding custom domain kandidat secara eksplisit; jangan memindahkan `biconnect.click` atau memakai wildcard yang menimpa produksi.
5. Bangun artefak staging terpisah dengan origin staging yang benar, uji lokal kembali, lalu deploy hanya setelah review. URL/path akhir harus ditentukan dari konfigurasi operator, bukan dibuat-buat di laporan ini.

**Rollback:** pertahankan proyek Pages dan deployment produksi yang sudah bekerja. Sebelum cutover apa pun, catat deployment ID, custom-domain mapping, DNS target/proxy/TLS dan rule yang relevan. Bila kandidat gagal, lepas hanya binding/route kandidat yang baru diotorisasi dan pertahankan Pages. Bila cutover produksi kelak diotorisasi lalu dibatalkan, pulihkan mapping/DNS dan deployment Pages yang dicatat, verifikasi sertifikat serta seluruh route lagi. Detail record aktual belum dibaca dari akun sehingga tidak diberikan perintah destruktif dengan nilai tebakan.

## H. META VERIFICATION

Status akhir kedua sistem: **NOT_VERIFIED**.

- Operator membuka Meta Sharing Debugger melalui akun yang berhak, memasukkan URL resmi, menjalankan scrape ulang dan mencatat HTTP status/waktu/error beserta URL canonical/gambar yang benar-benar diambil. Jangan menyamakan hasil curl/urllib/lokal dengan hasil Meta.
- Ulangi melalui proses WhatsApp Embedded Signup api.co.id yang sama, dengan URL HTTPS persis. Jangan memasukkan data usaha palsu atau mengganti identitas untuk menghindari pemeriksaan.
- Jika masih403, korelasikan request baru dengan CF-Ray/waktu dan minta penjelasan Cloudflare/api.co.id mengenai fetch yang sebenarnya. Bukti kontrol tersimpan lokal dapat membantu, tetapi bukan trace Meta. Jangan mengunggah token, cookie, password atau body error yang memuat IP.
- Keberhasilan Workers staging, bila kelak terjadi, masih bukan persetujuan otomatis untuk cutover produksi atau kelulusan onboarding WhatsApp.

## I. FINAL VERDICT

**LOCAL_FIX_READY** — perbaikan dan kandidat lokal telah diimplementasikan serta diuji. **Bukan META_VALIDATION_PASS.**

Batas eksternal: validasi aktual Meta/api.co.id, hostname dan izin staging, konfigurasi akun Cloudflare, review kebijakan bisnis serta persetujuan push/deployment. Source backend voucher, database, bot WhatsApp, Midtrans dan Ruijie tidak diubah dalam tugas website ini. Pekerjaan launcher yang sebelumnya terinterupsi tidak dianggap selesai oleh laporan website ini.
