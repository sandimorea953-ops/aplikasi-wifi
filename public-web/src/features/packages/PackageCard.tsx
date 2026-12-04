import { ArrowUpRight, Check, Clock3, Smartphone, Zap } from 'lucide-react'
import { duration, price, quota, type InternetPackage } from './catalog'

export function PackageCard({ item, onSelect, featured = false }: { item: InternetPackage; onSelect: (item: InternetPackage) => void; featured?: boolean }) {
  const chooseLabel = item.max_devices > 1
    ? `Pilih Paket ${quota(item)} GB, ${duration(item)}, ${item.max_devices} perangkat`
    : `Pilih Paket ${quota(item)} GB, ${duration(item)}`
  return <article className={`package-card ${featured ? 'package-featured' : ''}`}>
    <div className="package-top"><span className="package-label">{duration(item).toUpperCase()}</span>{featured && <span className="package-badge">Pilihan 30 hari</span>}</div>
    <h2 className="package-quota">{quota(item)}<span>GB</span></h2>
    <p className="package-description">{item.display_name && <strong>{item.display_name} · </strong>}{item.mock_only && <strong>MOCK · Kuota bersama · </strong>}{item.shared_quota && !item.mock_only && <strong>Kuota bersama · </strong>}{item.duration_minutes >= 20160 ? 'Lebih banyak ruang untuk aktivitasmu.' : item.duration_minutes >= 4320 ? 'Temani aktivitas dalam beberapa hari.' : 'Pilihan singkat sesuai kebutuhanmu.'}</p>
    <div className="package-price">{price(item.price_idr)}<span> / paket</span></div>
    <div className="package-divider" />
    <ul className="package-specs">
      <li><Clock3 size={16} aria-hidden="true" /> Masa aktif {duration(item)}</li>
      <li><Zap size={16} aria-hidden="true" /> Profil hingga {item.speed_mbps} Mbps</li>
      <li><Smartphone size={16} aria-hidden="true" /> {item.max_devices} perangkat per voucher</li>
    </ul>
    <button className={`button ${featured ? 'button-blue' : 'button-outline'} package-button`} onClick={() => onSelect(item)} aria-label={chooseLabel}>Pilih Paket <ArrowUpRight size={18} aria-hidden="true" /></button>
    {featured && <span className="package-footnote"><Check size={12} aria-hidden="true" /> Masa aktif terpanjang dalam katalog</span>}
  </article>
}
