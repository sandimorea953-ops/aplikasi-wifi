import { useRef, useState, type ReactNode } from 'react'
import { ArrowUpRight, Menu, Wifi, X } from 'lucide-react'
import { whatsAppUrl } from '../config/business'

export function Brand({ light = false }: { light?: boolean }) {
  return <a className={`brand ${light ? 'brand-light' : ''}`} href="/" aria-label="BiConnect, beranda">
    <span className="brand-icon"><Wifi size={23} strokeWidth={2.5} aria-hidden="true" /></span>
    <span>Bi<span className="brand-connect">Connect</span><small>INTERNET HOTSPOT</small></span>
  </a>
}

export function Layout({ path, children }: { path: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)
  const nav = [['/', 'Beranda'], ['/paket', 'Paket Internet'], ['/cek-voucher', 'Cek Voucher'], ['/cara-pembelian', 'Cara Pembelian'], ['/tentang', 'Tentang Kami']]
  return <>
    <a href="#konten" className="skip-link">Lewati ke konten</a>
    <header className="site-header">
      <div className="container header-inner">
        <Brand />
        <button ref={toggle} className="menu-toggle" aria-label={open ? 'Tutup navigasi' : 'Buka navigasi'} aria-expanded={open} aria-controls="primary-nav" onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</button>
        <nav id="primary-nav" className="nav-links" data-open={open} aria-label="Navigasi utama" onKeyDown={event => { if (event.key === 'Escape') { setOpen(false); toggle.current?.focus() } }}>
          {nav.map(([url, label]) => <a key={url} href={url} aria-current={path === url ? 'page' : undefined}>{label}</a>)}
          <a href={whatsAppUrl()} target="_blank" rel="noopener noreferrer" className="button button-dark nav-contact">Hubungi Kami <ArrowUpRight size={16} aria-hidden="true" /></a>
        </nav>
      </div>
    </header>
    <main id="konten" tabIndex={-1}>{children}</main>
    <footer className="site-footer">
      <div className="container footer-grid">
        <div className="footer-intro"><Brand light /><p>Pilihan kuota untuk kebutuhanmu.<br />Koneksi untuk aktivitas sehari-hari.</p><span className="footer-tag"><span /> Internet hotspot berbasis paket</span></div>
        <div><h2>Jelajahi</h2><a href="/paket">Paket Internet</a><a href="/cek-voucher">Cek Voucher</a><a href="/cara-pembelian">Cara Pembelian</a><a href="/tentang">Tentang Kami</a><a href="/kontak">Kontak</a></div>
        <div><h2>Informasi Layanan</h2><a href="/syarat-ketentuan">Syarat dan Ketentuan</a><a href="/kebijakan-privasi">Kebijakan Privasi</a><p className="footer-note">Ketersediaan layanan mengikuti<br />cakupan jaringan hotspot.</p></div>
      </div>
      <div className="container footer-bottom"><span>© {new Date().getFullYear()} BiConnect.</span><span>Terhubung, dengan pilihanmu.</span></div>
    </footer>
  </>
}
