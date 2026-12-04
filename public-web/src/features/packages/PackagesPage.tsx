import { useState } from 'react'
import { Info } from 'lucide-react'
import { PageHeading } from '../pages/InfoPages'
import { PackageCard } from './PackageCard'
import { packages, type InternetPackage } from './catalog'

export function PackagesPage({ onSelect }: { onSelect: (item: InternetPackage) => void }) {
  const [filter, setFilter] = useState<'semua' | 'harian' | 'mingguan' | 'bulanan' | 'multi'>('semua')

  const filteredPackages = packages.filter((item) => {
    if (filter === 'semua') return true
    if (filter === 'harian') return item.duration_minutes < 4320
    if (filter === 'mingguan') return item.duration_minutes >= 4320 && item.duration_minutes < 43200
    if (filter === 'bulanan') return item.duration_minutes >= 43200 && item.max_devices === 1
    if (filter === 'multi') return item.max_devices > 1
    return true
  })

  return (
    <>
      <PageHeading
        label="PILIH PAKETMU"
        title="Kebutuhanmu, pilihan kuotamu."
        description="Sepuluh pilihan paket hotspot resmi. Temukan kuota dan masa aktif yang sesuai, tanpa perlu menebak harganya."
      />
      <section className="container package-catalog" aria-label="Katalog paket internet">
        <div className="catalog-note">
          <span>10 PAKET INTERNET</span>
          <span>Profil hingga 5 Mbps · 1–3 perangkat per voucher · Katalog resmi terverifikasi</span>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', margin: '20px 0 24px' }} role="tablist" aria-label="Filter Kategori Paket">
          {[
            ['semua', 'Semua'],
            ['harian', 'Harian (< 3 Hari)'],
            ['mingguan', 'Mingguan (3–14 Hari)'],
            ['bulanan', 'Bulanan (30 Hari)'],
            ['multi', 'Multi-Perangkat'],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={filter === key}
              onClick={() => setFilter(key as any)}
              className="button"
              style={{
                minHeight: '38px',
                padding: '8px 16px',
                fontSize: '12px',
                borderRadius: '20px',
                background: filter === key ? 'var(--blue)' : '#f1f5f9',
                color: filter === key ? '#fff' : 'var(--ink)',
                border: '1px solid',
                borderColor: filter === key ? 'var(--blue)' : '#cbd5e1',
                cursor: 'pointer',
              }}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="package-grid">
          {filteredPackages.map((item) => (
            <PackageCard key={item.code} item={item} featured={item.code === 'BOT_30HARI_80GB' && filter === 'semua'} onSelect={onSelect} />
          ))}
        </div>

        <div className="notice catalog-disclaimer">
          <Info size={21} aria-hidden="true" />
          <p>
            Pastikan cakupan hotspot sebelum membeli. Kecepatan aktual bergantung pada kondisi jaringan dan lokasi. Pemesanan dilakukan melalui admin; pembayaran otomatis di website belum aktif.
          </p>
        </div>
      </section>
    </>
  )
}
