# Website publik BiConnect

## Ruang lingkup dan audit

Website berada di `public-web`, terpisah dari `admin-dashboard` dan `backend`.
Saat audit, `admin-dashboard` dan `whatsapp-bot` belum memiliki file aplikasi.
Backend FastAPI, katalog, adapter Midtrans, migrasi, dan pengujian dibaca untuk
memastikan kesesuaian. Tidak ada file backend, konfigurasi rahasia, integrasi
pembayaran, atau volume Docker yang diubah untuk website ini.

Website menampilkan layanan dan katalog. Website tidak menerima pembayaran,
tidak membuat order backend, tidak memiliki API key, dan tidak memanggil Ruijie.
Pemesanan hanya menyiapkan pesan WhatsApp setelah nomor resmi dikonfigurasi.
Tidak ada klaim terverifikasi atau kemitraan Xendit. Hasil verifikasi merchant
ditentukan oleh penyedia; website ini bukan jaminan persetujuan.

## Arsitektur

React + TypeScript + Vite, Tailwind CSS v4, Lucide, dan font lokal DM Sans/Plus
Jakarta Sans. Tidak ada font/CDN eksternal saat halaman dimuat. Ilustrasi koneksi
dibuat dengan CSS/SVG sendiri, bukan logo penyedia jaringan/pembayaran.

```text
public-web/
  src/
    App.tsx                   # Pemilihan halaman dan state ringkasan paket
    main.tsx                  # Hydration HTML atau render development
    prerender.tsx             # HTML statis, metadata, sitemap, robots
    config/site.ts            # Allowlist konfigurasi publik dan validasi kontak
    content/pages.ts          # Route, judul, meta description
    components/               # Layout, navigasi, footer, ilustrasi
    features/home/            # Beranda
    features/packages/        # Katalog, kartu, pesan, modal ringkasan
    features/pages/           # Pembelian, tentang, kontak, kebijakan
    styles.css                # Tema, layout mobile-first, reduced motion
  public/                     # Favicon, Open Graph, header Cloudflare
  scripts/                    # Verifikasi katalog dan bundle
  tests/                      # Playwright, aksesibilitas, responsivitas
  vercel.json                 # Build, route, dan security headers
```

Routing menggunakan tautan HTML standar. Build menghasilkan `index.html` untuk
masing-masing tujuh route, sehingga isi dan metadata tersedia tanpa JavaScript.
React mengaktifkan menu dan dialog setelah hydration. React Router tidak
diperlukan karena navigasi antarhalaman statis sudah mencukupi. Halaman 404 statis
disertakan; tidak ada fallback yang menyamarkan semua URL salah sebagai beranda.

Route: `/`, `/paket`, `/cara-pembelian`, `/tentang`, `/kontak`,
`/syarat-ketentuan`, `/kebijakan-privasi`.

## Menjalankan lokal (PowerShell)

Prasyarat Node.js 22.12+ atau 24 LTS dan npm. Dari workspace:

```powershell
Set-Location C:\Users\CYBORG\BiConnect\public-web
npm.cmd ci
npm.cmd run dev
```

Buka <http://127.0.0.1:5173> di browser. `npm.cmd` menghindari kebijakan eksekusi
PowerShell terhadap `npm.ps1`. Jika wrapper npm terhambat pada mesin ini,
jalankan CLI yang sama langsung dengan Node:

```powershell
node 'C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js' run dev
```

Build dan preview production:

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
npm.cmd run check:catalog
npm.cmd run check:bundle
npm.cmd run preview
```

Preview tersedia di <http://127.0.0.1:4173>. Development server menampilkan React
secara langsung; build production menambahkan HTML statis/metadata per halaman.
File `dist` dan `.ssr` adalah hasil build lokal, diabaikan Git.

## Konfigurasi bisnis publik

Salin `public-web/.env.example` ke `public-web/.env.local` **hanya jika file tujuan
belum ada**. Jangan menyalin `.env` root atau `backend/.env` ke frontend.
Vite memakai environment di folder frontend, bukan konfigurasi backend.

| Variabel | Isi pemilik |
| --- | --- |
| WhatsApp (`src/config/business.ts`) | Nomor resmi 6285121114667, dikonfirmasi pemilik; tidak diambil dari environment |
| `VITE_BUSINESS_EMAIL` | Email bisnis yang aktif |
| `VITE_BUSINESS_HOURS` | Jam layanan yang sudah dikonfirmasi |
| `VITE_BUSINESS_OWNER` | Identitas pemilik/badan usaha yang benar dan boleh dipublikasikan |
| `VITE_BUSINESS_ADDRESS` | Alamat usaha/wilayah layanan yang benar dan boleh dipublikasikan |
| `VITE_SITE_URL` | Origin domain HTTPS resmi, tanpa path atau kredensial |

Semua `VITE_*` adalah **data publik** dan dapat masuk bundle/HTML. Jangan pernah
memasukkan Server Key, password, token, URL database, atau API key backend.
Restart development server atau build ulang setelah mengubah konfigurasi.
Email tidak valid diperlakukan sebagai belum tersedia. Nomor WhatsApp resmi berasal dari satu konfigurasi terpusat; variabel lama `VITE_BUSINESS_WHATSAPP` tidak digunakan. Tidak ada nomor,
alamat, identitas, atau jam layanan buatan yang disertakan.

Saat memilih paket, dialog menampilkan ringkasan, harga, dan status kesiapan
pemesanan. Tautan WhatsApp resmi `wa.me/6285121114667` memuat kode paket dan harga
dalam pesan yang di-URL-encode; pelanggan tetap harus mengirim sendiri pesan
tersebut. Tombol Hubungi Kami dan tombol WhatsApp pada halaman Kontak memakai nomor resmi yang sama.
Tidak ada QRIS, formulir pembayaran, atau pengubahan status PAID pada frontend.

## Katalog dan integrasi backend selanjutnya

`src/features/packages/catalog.json` adalah salinan lokal sementara dari katalog
backend. Belum ada backend publik/CORS yang dihubungkan. Semua enam kode,
harga integer rupiah, kuota, durasi, batas satu perangkat, serta profil 5 Mbps
harus tetap sama dengan `backend/app/domain/packages.py`.

`npm.cmd run check:catalog` mengimpor hanya modul katalog backend lewat virtual
environment dan membandingkan data publik; tidak memuat `.env` atau konfigurasi
rahasia. Jalankan lagi saat harga/paket backend berubah, lalu perbarui salinan
secara sengaja sebelum build/publikasi.

Integrasi mendatang dapat mengganti sumber katalog dengan `GET /packages`
publik. Order dan pembayaran harus melalui backend perantara dengan otorisasi
yang sesuai pelanggan; API key bot/backend saat ini tidak boleh ditempel pada
browser. Jangan mengubah Midtrans menjadi Xendit hanya karena website digunakan
untuk pengajuan merchant Xendit.

## SEO dan aksesibilitas

Setiap halaman memiliki judul, deskripsi, dan Open Graph. Favicon dan cover
BiConnect lokal (SVG sumber dan PNG 1200 × 630 untuk sharing) disertakan. Cover
dapat dibuat ulang dengan `node scripts/generate-og.mjs` menggunakan browser
pengujian lokal, tanpa panggilan jaringan. Lisensi font disertakan otomatis
dalam `dist/font-licenses.txt`. Selama `VITE_SITE_URL` belum diisi dengan domain
valid, build memakai `noindex, nofollow`, `robots.txt` melarang crawling, dan
sitemap kosong. Tidak ada canonical/domain palsu. Isi URL domain resmi dan build
ulang untuk menghasilkan canonical, sitemap tujuh halaman, dan indexing aktif.
Halaman 404 selalu noindex. Pastikan preview/draf tidak diajukan sebagai situs
final sebelum data usaha dan kebijakan disetujui.

Navigasi memakai landmark semantik, skip link, fokus terlihat, menu keyboard,
dan dialog native dengan fokus terperangkap, Escape, serta pengembalian fokus.
Animasi menghormati `prefers-reduced-motion`. Pemeriksaan responsivitas mencakup
desktop, layar ponsel, dan tablet; ini bukan sertifikasi aksesibilitas atau bukti
pengujian pada perangkat fisik iPhone/Android.

## Pengujian

```powershell
Set-Location C:\Users\CYBORG\BiConnect\public-web
npm.cmd run build
npm.cmd run test:unit
npm.cmd test
```

Playwright menggunakan Edge yang sudah tersedia pada lokasi standar Windows.
Pada mesin lain tanpa browser kompatibel, pasang browser pengujian dengan
`npx.cmd playwright install chromium` setelah menyetujui unduhannya. Tes memakai
build production dan menjalankan preview sementara, tidak melakukan deployment.
Tes pemesanan memeriksa nomor resmi dan pesan keenam paket. Tes indexing baseline memakai domain kosong; jangan setel `VITE_SITE_URL` saat menjalankan baseline tersebut. Artefak/screenshot berada di `test-results` (diabaikan Git).

Scan bundle memeriksa pola kredensial umum, source map, file privat, dan
connection string; scan tidak membaca atau mencetak isi secret lokal. Ini bukan
jaminan deteksi semua kemungkinan secret. Review manual konfigurasi publik dan
output build tetap diperlukan sebelum publikasi.

Regression backend:

```powershell
Set-Location C:\Users\CYBORG\BiConnect\backend
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
```

Tes backend memakai PostgreSQL development serta mock Midtrans, bukan transaksi
uang sungguhan. Schema uji baru yang dibuat suite dibersihkan oleh suite;
database aplikasi dan Docker volume tidak dihapus.

## Hasil verifikasi aktual

- Instalasi: 195 paket terpasang, audit npm melaporkan 0 vulnerabilities.
- TypeScript typecheck: lulus. ESLint: lulus. Build production: lulus, menghasilkan
  tujuh halaman HTML dan halaman 404. Paket dikunci dalam `package-lock.json`.
- Dua unit test validasi kontak/domain: lulus, tanpa skipped.
- **36 tes browser lulus**, tanpa gagal/skipped, pada Edge headless berbasis
  Chromium: viewport desktop 1440 × 1000, emulasi iPhone 13, dan tablet 768 × 1024.
  Termasuk routing langsung, metadata, hydration, pemeriksaan axe WCAG A/AA,
  overflow horizontal, menu mobile, dialog keyboard/Escape/pengembalian fokus,
  tautan internal, reduced motion, dan konten HTML tanpa JavaScript.
- Screenshot desktop/ponsel diperiksa secara visual. Ini bukan pengujian Safari,
  perangkat fisik, ataupun jaminan semua kebutuhan aksesibilitas terpenuhi.
- Katalog: keenam paket cocok dengan backend. Scan 15 artefak teks publik tidak
  menemukan pola credential umum, connection string, source map, atau file privat.
  Tidak ada nilai `.env` yang dibaca/dicetak oleh script scan.
- Development server di port 5173 berhasil dijalankan; `/`, `/paket`, `/kontak`,
  dan `/syarat-ketentuan` mengembalikan HTTP 200. Server verifikasi dihentikan
  setelah pemeriksaan; jalankan kembali dengan perintah di atas.
- Regression backend: **73 lulus, 0 gagal, 0 skipped** pada PostgreSQL development
  dan mock Midtrans. Seluruh implementasi Midtrans, migrasi, dan konfigurasi backend
  dipertahankan. Tidak ada transaksi eksternal atau operasi akun Ruijie.

Koreksi selama QA: preview Vite awalnya memakai HTML beranda untuk URL lain;
middleware MPA kini menyajikan HTML route yang tepat. Tiga label yang kurang
kontras diperbaiki; seluruh pemeriksaan aksesibilitas otomatis kemudian lulus.
Sandbox Windows membatasi esbuild/Edge, sehingga instalasi jaringan, build, dan
tes browser dijalankan dengan izin eksekusi yang sesuai. Tidak ada instalasi
browser/sistem baru. npm memperingatkan status dukungan ESLint 9, dan backend
masih menampilkan peringatan deprecation Starlette TestClient; keduanya tidak
menggagalkan pengujian. Pembaruan toolchain dapat dijadwalkan terpisah.

File baru hanya berada di `public-web/` dan `docs/PUBLIC_WEBSITE.md`. Folder baru
mencakup source React/TypeScript, CSS, konfigurasi Vite/TypeScript/ESLint,
package manifest/lock, `.env.example`, `.gitignore`, konfigurasi Vercel/Pages,
aset lokal, script build/scan, dan tes. Tidak ada file aplikasi lama yang dihapus
atau ditimpa. **Belum ada deployment**; informasi kontak, identitas usaha, domain,
serta kebijakan final masih harus dilengkapi/disetujui pemilik.

## Deployment — panduan saja, belum dijalankan

### Vercel

1. Setelah pemilik menyetujui publikasi, hubungkan repository atau siapkan proyek.
2. Root Directory: `public-web`. Framework: Vite. Node: versi kompatibel.
3. Install: `npm ci`. Build: `npm run build`. Output: `dist`.
4. Isi hanya konfigurasi bisnis publik di environment hosting. Isi domain resmi.
5. `vercel.json` menyiapkan route halaman statis dan security headers. Verifikasi
   refresh direct URL, halaman 404, dan header setelah deployment disetujui.

### Cloudflare Pages

1. Setelah izin publikasi, pilih proyek Pages dan hubungkan repository.
2. Root: `public-web`. Build: `npm run build`. Output: `dist`. Node 22.12+.
3. Isi konfigurasi publik. HTML per direktori menangani route; `404.html` mencegah
   fallback SPA untuk URL salah. `_headers` menerapkan header pada aset statis.
4. Periksa domain, sitemap, canonical, navigasi, dan kontak pada hasil deployment.

Jangan mengunggah seluruh workspace atau `.ssr`, `.env`, backend, `.venv`, maupun
file Docker. Hanya `dist` adalah artefak statis yang dipublikasikan. Tidak ada
perintah deploy atau upload yang dijalankan pada pekerjaan ini.

Referensi: [Vite static deployment](https://vite.dev/guide/static-deploy),
[Tailwind + Vite](https://tailwindcss.com/docs/installation/using-vite).

## Checklist sebelum publikasi dan pengajuan merchant

- [ ] Nama pemilik/identitas usaha benar dan boleh ditampilkan.
- [ ] Nomor WhatsApp resmi aktif, email bisnis, dan jam layanan telah dikonfirmasi.
- [ ] Alamat usaha dan cakupan layanan hotspot telah diisi dengan data nyata.
- [ ] Paket/harga sesuai backend, batas perangkat dan kecepatan dijelaskan.
- [ ] Waktu aktivasi, sisa kuota, bantuan, dan prosedur pembelian disetujui pemilik.
- [ ] Kebijakan refund final: kelayakan, batas waktu, kanal, biaya, dan pemrosesan.
- [ ] Privasi final sesuai praktik nyata: identitas pengelola, penyedia, retensi,
      penghapusan, akses, kontak permintaan, dan tanggal berlaku.
- [ ] Penanda draf diganti hanya setelah pemilik menyetujui isi final.
- [ ] Domain HTTPS resmi diisi; metadata, sitemap, kontak, dan semua route dicek.
- [ ] Tidak ada klaim kemitraan/verifikasi, testimoni, atau jaminan fiktif.
- [ ] Persyaratan merchant terbaru diperiksa langsung di dashboard Xendit.
- [ ] Pengguna menyetujui deployment; belum ada deployment otomatis.


## Pembaruan kontak WhatsApp resmi

Nomor Business telah dikonfirmasi pemilik: nasional 085121114667, internasional
6285121114667. Satu sumber konfigurasi publik adalah
`public-web/src/config/business.ts`, dengan helper `whatsAppUrl(message)` yang
memakai `encodeURIComponent`. Nomor ini memang ditujukan untuk publik, bukan secret.
Tidak perlu menambahkan environment variable WhatsApp pada Cloudflare Pages.
Header, halaman kontak, serta ringkasan keenam paket menggunakan sumber yang sama.
Tautan memakai HTTPS, `target="_blank"`, dan `rel="noopener noreferrer"`; halaman
tidak mengirim pesan secara otomatis, melainkan menyiapkan pesan untuk pelanggan.

Pembayaran otomatis tetap belum aktif. Tidak ada request ke endpoint backend,
perubahan PAID, QRIS, database, Midtrans, atau provisioning Ruijie. Sinkronisasi ke
repository publikasi hanya mencakup source frontend, contoh konfigurasi kosong,
tes terkait, dan README. Push main mengikuti pipeline Git Cloudflare Pages yang
sudah dihubungkan; tidak ada perintah deploy manual atau perubahan pengaturan
hosting yang dilakukan.

Verifikasi perubahan kontak: typecheck, lint, build, scan bundle, dan kesesuaian katalog lulus. Tiga unit test dan 42 tes browser lulus tanpa gagal/skipped pada salinan publikasi yang disinkronkan. Pengujian pesan tidak membuka WhatsApp atau mengirim pesan sungguhan.

Commit publikasi WhatsApp: `709008b0a9da96252aa2a82f9e1fb407057f6ccb`, berhasil di-push ke main. Check GitHub Cloudflare Pages untuk commit ini completed/success (Deployed successfully). Halaman https://biconnect-web.pages.dev/kontak mengembalikan HTTP 200 dan memuat URL WhatsApp resmi; aset JavaScript sesuai build terbaru. Verifikasi nomor pada HTML menghapus komentar pemisah teks React sebelum perbandingan. Tidak ada deploy manual.


## Pembaruan cakupan layanan

Area yang dikonfirmasi pemilik: Batalyon B Pelopor. Jenis layanan adalah internet
hotspot berbasis jaringan Wi-Fi, hanya dapat digunakan pada area yang terjangkau
sinyal Wi-Fi BiConnect. Data terpusat pada `src/config/business.ts` dan ditampilkan
di Beranda, Tentang Kami, Kontak, serta Cara Pembelian. Nama lokasi menunjukkan
cakupan Wi-Fi saja, bukan klaim afiliasi, kepemilikan, sponsor, atau kerja sama
dengan pengelola lokasi. Tidak ada alamat jalan, koordinat, atau lambang institusi
yang ditambahkan. WhatsApp tetap 085121114667 / 6285121114667. Semua harga paket
serta backend, Midtrans, PostgreSQL, dan Ruijie dipertahankan.

Validasi pembaruan cakupan: typecheck, lint, production build, kesesuaian katalog dan audit kredensial lulus. Empat unit test dan 45 tes browser desktop/ponsel/tablet lulus tanpa gagal/skipped. Delapan perubahan frontend/tes/README disiapkan pada repository publikasi; tidak ada perubahan backend atau data operasional.

Publikasi: commit `61b05f524f511867cf1852a6c73732807a442e49` berhasil di-push ke main. Cloudflare Pages: completed/success, Deployed successfully. Beranda, Tentang, Kontak dan Cara Pembelian diverifikasi pada URL publik dengan informasi cakupan dan penjelasan tanpa afiliasi.
