import { Info } from 'lucide-react'
import { PageHeading } from '../pages/InfoPages'
import { PackageCard } from './PackageCard'
import { packages, type InternetPackage } from './catalog'

export function PackagesPage({ onSelect }: { onSelect: (item: InternetPackage) => void }) {
  return <><PageHeading label="PILIH PAKETMU" title="Kebutuhanmu, pilihan kuotamu." description="Delapan pilihan paket hotspot. Temukan kuota dan masa aktif yang sesuai, tanpa perlu menebak harganya." /><section className="container package-catalog" aria-label="Katalog paket internet"><div className="catalog-note"><span>8 PAKET INTERNET</span><span>Profil hingga 5 Mbps · 1–3 perangkat per voucher; paket 2/3 HP masih MOCK</span></div><div className="package-grid">{packages.map((item, index) => <PackageCard key={item.code} item={item} featured={index === 0} onSelect={onSelect} />)}</div><div className="notice catalog-disclaimer"><Info size={21} aria-hidden="true" /><p>Pastikan cakupan hotspot sebelum membeli. Kecepatan aktual bergantung pada kondisi jaringan dan lokasi. Pemesanan dilakukan melalui admin; pembayaran otomatis di website belum aktif.</p></div></section></>
}
