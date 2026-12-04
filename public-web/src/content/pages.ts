export const pages = [
  { path: '/', title: 'Internet Hotspot Praktis', description: 'Kenali BiConnect: paket internet hotspot 2–200 GB dengan masa aktif 8 jam hingga 30 hari. Lihat paket dan cara pembeliannya.' },
  { path: '/paket', title: 'Paket Internet', description: 'Bandingkan sepuluh paket hotspot BiConnect mulai Rp5.000. Pilihan 2–200 GB, profil hingga 5 Mbps, dan 1–3 perangkat sesuai paket.' },
  { path: '/cek-voucher', title: 'Cek Voucher', description: 'Periksa status voucher internet dan riwayat pembelian hotspot BiConnect Anda menggunakan nomor WhatsApp.' },
  { path: '/cara-pembelian', title: 'Cara Pembelian', description: 'Pelajari alur pembelian paket BiConnect melalui admin, verifikasi pembayaran, penerimaan kredensial, dan login hotspot.' },
  { path: '/tentang', title: 'Tentang BiConnect', description: 'BiConnect menyediakan paket internet hotspot dengan pilihan kuota dan masa aktif. Kenali layanan serta informasi usaha yang tersedia.' },
  { path: '/kontak', title: 'Kontak', description: 'Temukan informasi kontak resmi BiConnect untuk menanyakan cakupan hotspot, paket internet, dan bantuan pembelian.' },
  { path: '/syarat-ketentuan', title: 'Syarat dan Ketentuan', description: 'Draf ketentuan layanan hotspot BiConnect: kuota, masa aktif, batas perangkat, pembelian, bantuan, dan kebijakan pengembalian dana.' },
  { path: '/kebijakan-privasi', title: 'Kebijakan Privasi', description: 'Draf informasi privasi BiConnect mengenai nomor WhatsApp, data pesanan, status transaksi, dan kredensial layanan hotspot.' },
]
export const normalizePath = (path: string) => path === '/' ? path : path.replace(/\/+$/, '')
export const getPage = (path: string) => pages.find(page => page.path === normalizePath(path)) ?? {
  path: '/404', title: 'Halaman Tidak Ditemukan', description: 'Halaman yang Anda cari tidak tersedia. Kembali ke beranda BiConnect.',
}
