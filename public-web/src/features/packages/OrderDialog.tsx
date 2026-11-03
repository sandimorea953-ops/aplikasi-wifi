import { useEffect, useRef } from 'react'
import { ArrowUpRight, Info, X } from 'lucide-react'
import { whatsAppUrl } from '../../config/business'
import { duration, orderMessage, price, quota, type InternetPackage } from './catalog'

export function OrderDialog({ item, onClose }: { item: InternetPackage; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const dialog = ref.current
    dialog?.showModal()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = overflow; dialog?.close(); previous?.focus() }
  }, [])
  return <dialog className="order-dialog" ref={ref} onClose={onClose} aria-labelledby="order-title" aria-describedby="order-description" onClick={event => { if (event.target === event.currentTarget) ref.current?.close() }}>
    <div className="dialog-content">
      <button className="icon-button dialog-close" aria-label="Tutup ringkasan paket" onClick={() => ref.current?.close()}><X size={22} /></button>
      <span className="eyebrow">PILIHANMU</span><h2 id="order-title">Paket {quota(item)} GB</h2>
      <p id="order-description">Periksa pilihanmu sebelum menghubungi admin.</p>
      <dl className="order-summary"><div><dt>Kode paket</dt><dd>{item.code}</dd></div><div><dt>Masa aktif</dt><dd>{duration(item)}</dd></div><div><dt>Profil / perangkat</dt><dd>Hingga 5 Mbps / {item.max_devices} perangkat</dd></div><div className="summary-total"><dt>Harga paket</dt><dd>{price(item.price_idr)}</dd></div></dl>
      <p className="notice"><Info size={18} aria-hidden="true" />Pastikan lokasi Anda berada dalam cakupan hotspot sebelum membeli. Pembayaran otomatis di website belum aktif.</p>
      {item.mock_only ? <p className="notice">SIMULASI / MOCK saja. Profil Ruijie belum terverifikasi. Uji melalui simulator lokal; pemesanan nyata paket ini belum diaktifkan.</p> : <a className="button button-blue full-width" href={whatsAppUrl(orderMessage(item))} target="_blank" rel="noopener noreferrer">Pesan melalui WhatsApp <ArrowUpRight size={18} aria-hidden="true" /></a>}
      <a className="text-link dialog-help" href="/cara-pembelian">Pelajari cara pembelian <ArrowUpRight size={14} aria-hidden="true" /></a>
    </div>
  </dialog>
}
