# M7.4-M7.6 - H-1 dan pembelian voucher baru (MOCK)

Tanggal: 28 Oktober 2026. Ini pembelian kode baru, **bukan renewal akun**. Kode baru tidak otomatis aktif atau mengganti voucher lama.

## Eligibility dan lifecycle

Job H-1 hanya direncanakan untuk voucher owned dengan verified **fake** activation+expiry, snapshot fresh/complete, status IN_USE, belum diketahui depleted/expired/anomali, operational consent aktif. Default consent false. Marketing consent terpisah untuk offer BUY/NOT_NOW. Clock internal UTC; pesan WIB.

Target expiry-24jam, tolerance terlambat maksimal15menit. Durasi <=24jam (paket8jam dan1hari) dikecualikan eksplisit, sehingga tidak muncul pengingat instan saat aktivasi. Tidak memakai waktu bayar/purchase untuk expiry. Job dapat SCHEDULED lebih awal; freshness/ownership/consent/status/expiry dievaluasi lagi sebelum send. Pengiriman yang melewati expiry atau window tidak dilakukan.

Key persisten: SHA256(type H24 + voucher UUID + verified expiry UTC). Job menyimpan customer/voucher reference, scheduled time, verified expiry, status, attempts, hashed provider reference, sent/delivered timestamps, failure dan choice. Message dienkripsi, tanpa kode voucher. Expiry berubah membatalkan job lama; opt-out membatalkan pending send. Stale evidence dapat dijadwalkan ulang untuk expiry yang sama setelah evidence kembali fresh; successful job tidak diulang.

Lifecycle penggunaan disimpan terpisah: PAID/PAYMENT_VERIFIED -> CODE_ALLOCATED -> CODE_DELIVERED tidak berarti ACTIVE. UNUSED hanya berubah menjadi IN_USE dalam fixture melalui event aktivasi eksplisit. Habisnya voucher lama tidak mengaktifkan kode baru.

## Dua varian template

A. Notice operasional tanpa promosi: package+verified expiry WIB; tanpa ajakan beli atau buttons.

B. Offer: expiry, penawaran kode cadangan, disclaimer bahwa kode baru tidak langsung aktif, dan dua actions: BUY_NEW_VOUCHER / NOT_NOW.

Fake adapter menggunakan official-shaped `type=template`, language id, body parameters dan quick_reply button payloads. Nama `mock_biconnect_expiry_notice` / `mock_biconnect_expiry_offer` adalah **fixture**, bukan template terdaftar/disetujui. `template_available` hanya simulasi ketersediaan. Category notice merupakan kandidat non-promotional; category offer harus direview sebagai marketing, bukan dipaksakan utility.

Kebijakan yang dibaca: [WhatsApp Business Messaging Policy](https://whatsappbusiness.com/policy/) mewajibkan opt-in, penghormatan opt-out, dan approved templates untuk business initiation/di luar window24jam. [Pricing resmi](https://whatsappbusiness.com/products/platform-pricing/) membedakan kategori serta market dan menghitung biaya pada delivered message; tidak ada tarif numerik yang di-hardcode atau charge saat tes. [Kategori marketing](https://whatsappbusiness.com/products/conversation-categories/marketing/) dan [utility](https://whatsappbusiness.com/products/conversation-categories/utility/) tidak dipertukarkan tanpa approval.

[Official Meta Postman interactive template](https://www.postman.com/meta/whatsapp-business-platform/request/lwtlz1k/send-message-template-interactive) memberi bentuk template/button. [Meta-hosted template type](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/types/TemplateObject/) juga mendokumentasikan body/quick_reply; SDK archived ini tidak dipasang sebagai dependency. Direct developer categorization page terkena429 saat audit. Current entitlement, kategori, versi, payload limits dan approval harus divalidasi untuk akun yang sah sebelum LIVE. Batas ID64karakter di kode adalah batas internal konservatif, bukan klaim limit vendor yang telah disertifikasi.

## Context action dan unified flow

Button ID menggunakan B_/N_ + job UUID + HMAC terikat actor+expiry, bukan label tombol. Signature webhook dan mapping customer fake existing diperiksa sebelum action. Customer biasa tidak bisa mengganti sender/role untuk masuk jalur admin.

BUY membuka katalog delapan paket melalui service existing. Tidak membuat order sampai pemilihan paket dan konfirmasi. Payment verification, inventory allocation, fallback dan delivery tetap M4-M6. Replay BUY tidak mengubah current state pembelian berikutnya atau membuat order ganda.

NOT_NOW menyimpan pilihan dan kembali menu, tanpa order/payment/allocation; bukan opt-out semua notifikasi. Choice berbeda pada konteks yang sudah dipakai ditolak. Context asing, dipalsukan, expired, source expiry berubah, atau consent dicabut ditolak. Button tidak ditampilkan di response admin; hanya owner pada notification endpoint.

UI simulator memakai jalur chat `bot.message` yang sama dengan text/interactive/template-button fake Meta. Signed fake status callback atau receipt simulator mengubah SENT menjadi DELIVERED secara terpisah. Reminder code tidak berisi voucher redemption secret.

## Skenario E2E

1. Pilih50GB, konfirmasi, signed payment mock SUCCESS, allocate dan deliver.
2. Usage tetap UNUSED tanpa activation/expiry.
3. Operator memilih fake activation mendekati H-1; snapshot menjadi verified-fake IN_USE.
4. Customer consent operasional dan offer; scheduler membuat satu job.
5. Fake template SENT; DELIVERED hanya setelah receipt.
6. BUY membuka katalog; pilih paket dan konfirmasi lagi.
7. Payment/fulfillment kedua menghasilkan kode baru UNUSED; voucher lama masih IN_USE secara independen.

API/service, fake Meta inbound/outbound, browser desktop/mobile, NOT_NOW, concurrency dan failure scenarios tercakup tes. Lihat [laporan M7](M7_FINAL_ENGINEERING_REPORT.md).
