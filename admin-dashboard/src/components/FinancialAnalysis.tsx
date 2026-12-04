import { useId, useState } from 'react'
import {
  Calculator,
  Download,
  Info,
  Layers,
  PieChart,
  Scale,
  ShieldAlert,
  Sliders,
  TrendingUp,
  Wifi,
} from 'lucide-react'
import { rupiah } from '../lib/format'
import { Badge } from './UI'

export interface PackageEco {
  code: string
  name: string
  price: number
  quotaGb: number
  durationHours: number
  speedMbps: number
  maxDevices: number
  isPromoTariff?: boolean
  promoNote?: string
}

// Authoritative Canonical 10-Package BOT Catalog (M19.4 / M20.2 Baseline)
export const AUTHORITATIVE_BOT_CATALOG: PackageEco[] = [
  { code: 'BOT_8JAM_2GB', name: '2 GB · 8 Jam', price: 5000, quotaGb: 2, durationHours: 8, speedMbps: 5, maxDevices: 1 },
  { code: 'BOT_1HARI_5GB', name: '5 GB · 24 Jam', price: 10000, quotaGb: 5, durationHours: 24, speedMbps: 5, maxDevices: 1 },
  { code: 'BOT_3HARI_15GB', name: '15 GB · 3 Hari', price: 20000, quotaGb: 15, durationHours: 72, speedMbps: 5, maxDevices: 1 },
  { code: 'BOT_7HARI_30GB', name: '30 GB · 7 Hari', price: 30000, quotaGb: 30, durationHours: 168, speedMbps: 5, maxDevices: 1 },
  { code: 'BOT_14HARI_50GB', name: '50 GB · 14 Hari', price: 50000, quotaGb: 50, durationHours: 336, speedMbps: 5, maxDevices: 1 },
  { code: 'BOT_30HARI_80GB', name: '80 GB · 30 Hari', price: 80000, quotaGb: 80, durationHours: 720, speedMbps: 5, maxDevices: 1 },
  { code: 'BOT_30HARI_100GB', name: '100 GB · 30 Hari', price: 100000, quotaGb: 100, durationHours: 720, speedMbps: 5, maxDevices: 1 },
  {
    code: 'BOT_30HARI_150GB_1HP',
    name: '150 GB · 1 HP · 30 Hari',
    price: 35000,
    quotaGb: 150,
    durationHours: 720,
    speedMbps: 5,
    maxDevices: 1,
    isPromoTariff: false,
    promoNote: 'Harga saat ini sesuai keputusan M57: Rp 35.000 / 1 HP dan Rp 150.000 / 2 HP',
  },
  { code: 'BOT_2AKUN_150GB', name: '150 GB · 2 HP · 30 Hari (Shared)', price: 150000, quotaGb: 150, durationHours: 720, speedMbps: 5, maxDevices: 2 },
  { code: 'BOT_3AKUN_200GB', name: '200 GB · 3 HP · 30 Hari (Shared)', price: 200000, quotaGb: 200, durationHours: 720, speedMbps: 5, maxDevices: 3 },
]

export function FinancialAnalysis() {
  const [activeTab, setActiveTab] = useState<'SUMMARY' | 'ASSUMPTIONS' | 'UNIT_ECONOMICS' | 'GATEWAYS' | 'BREAK_EVEN'>('SUMMARY')
  const [fixedCostInput, setFixedCostInput] = useState<number>(2500000) // Default: Rp 2.500.000 / bln (Starlink + Listrik)
  const [estGbCostInput, setEstGbCostInput] = useState<number>(300) // Default: Rp 300 / GB variable
  const [selectedGateway, setSelectedGateway] = useState<'DOKU' | 'MAYAR' | 'MIDTRANS'>('DOKU')
  const [promo150GbPrice, setPromo150GbPrice] = useState<number>(35000)

  const fixedCostInputId = useId()
  const estGbCostInputId = useId()
  const promoPriceInputId = useId()

  // Calculate gateway fee
  function calculateGatewayFee(price: number, gateway: 'DOKU' | 'MAYAR' | 'MIDTRANS') {
    switch (gateway) {
      case 'DOKU':
        return Math.round(price * 0.007) // DOKU QRIS: 0.7%
      case 'MAYAR':
        return Math.round(price * 0.015 + 1500) // Mayar: 1.5% + Rp 1.500 flat fee
      case 'MIDTRANS':
        return Math.round(price * 0.007) // Midtrans QRIS: 0.7%
      default:
        return 0
    }
  }

  // Active catalog incorporating interactive promo sensitivity price
  const activeCatalog: PackageEco[] = AUTHORITATIVE_BOT_CATALOG.map((p) => {
    if (p.code === 'BOT_30HARI_150GB_1HP') {
      return { ...p, price: promo150GbPrice }
    }
    return p
  })

  // Blended average metrics
  const totalCatalogRevenue = activeCatalog.reduce((acc, p) => acc + p.price, 0)
  const averageVoucherPrice = Math.round(totalCatalogRevenue / activeCatalog.length)
  const averageVoucherMargin = Math.round(
    activeCatalog.reduce((acc, p) => {
      const fee = calculateGatewayFee(p.price, selectedGateway)
      const bwCost = p.quotaGb * estGbCostInput
      return acc + (p.price - fee - bwCost)
    }, 0) / activeCatalog.length,
  )

  const breakEvenUnits = averageVoucherMargin > 0 ? Math.ceil(fixedCostInput / averageVoucherMargin) : 0

  // CSV Export handler
  function exportCsv() {
    const headers = [
      'Kode Paket',
      'Nama Paket',
      'Harga Resmi (IDR)',
      'Kuota (GB)',
      'Durasi (Jam)',
      'Maks Perangkat',
      'Kecepatan (Mbps)',
      'Biaya Gateway (IDR)',
      'Biaya Bandwidth Estimasi (IDR)',
      'Margin Bersih (IDR)',
      'Margin Persen (%)',
      'Harga per GB (IDR)',
    ]

    const rows = activeCatalog.map((pkg) => {
      const fee = calculateGatewayFee(pkg.price, selectedGateway)
      const bwCost = pkg.quotaGb * estGbCostInput
      const netMargin = pkg.price - fee - bwCost
      const marginPct = Math.round((netMargin / pkg.price) * 100)
      const costPerGb = Math.round(pkg.price / pkg.quotaGb)

      return [
        `"${pkg.code}"`,
        `"${pkg.name}"`,
        pkg.price,
        pkg.quotaGb,
        pkg.durationHours,
        pkg.maxDevices,
        pkg.speedMbps,
        fee,
        bwCost,
        netMargin,
        marginPct,
        costPerGb,
      ].join(',')
    })

    const csvContent = 'data:text/csv;charset=utf-8,' + [headers.join(','), ...rows].join('\n')
    const encodedUri = encodeURI(csvContent)
    const link = document.createElement('a')
    link.setAttribute('href', encodedUri)
    link.setAttribute('download', `biconnect_unit_economics_${selectedGateway.toLowerCase()}.csv`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  return (
    <div className="financial-analysis-container space-y-6">
      {/* Top Banner Notice */}
      <div className="info-banner" style={{ borderLeft: '4px solid #3b82f6', background: '#eff6ff' }}>
        <Calculator size={20} style={{ color: '#2563eb', flexShrink: 0 }} />
        <div>
          <strong style={{ color: '#1e40af', display: 'block', marginBottom: 2 }}>
            ANALISIS HARGA, MARGIN UNIT &amp; KELAYAKAN FINANSIAL OPERASIONAL (DESIGN SYSTEM V2)
          </strong>
          <p style={{ color: '#1e3a8a', margin: 0 }}>
            Modul pemodelan ekonomi unit 10 paket BOT resmi BiConnect. Mengevaluasi struktur pendapatan, potongan gateway
            (DOKU vs. Mayar vs. Midtrans), biaya variabel per GB, dan titik impas (break-even). Data berlabel{' '}
            <code>CONFIGURED</code> bersumber dari katalog resmi; data <code>ESTIMATED</code> menggunakan estimasi industri;
            dan parameter operasional aktual bertanda <code>REQUIRED_INPUT</code>.
          </p>
        </div>
      </div>

      {/* Progressive Disclosure Navigation Tabs */}
      <div className="filter-bar" style={{ gap: 8, flexWrap: 'wrap' }}>
        <button
          type="button"
          className={`button ${activeTab === 'SUMMARY' ? 'primary' : 'secondary'}`}
          onClick={() => setActiveTab('SUMMARY')}
        >
          <PieChart size={14} /> Ringkasan Finansial
        </button>
        <button
          type="button"
          className={`button ${activeTab === 'ASSUMPTIONS' ? 'primary' : 'secondary'}`}
          onClick={() => setActiveTab('ASSUMPTIONS')}
        >
          <Info size={14} /> Asumsi Biaya &amp; Legalitas
        </button>
        <button
          type="button"
          className={`button ${activeTab === 'UNIT_ECONOMICS' ? 'primary' : 'secondary'}`}
          onClick={() => setActiveTab('UNIT_ECONOMICS')}
        >
          <Layers size={14} /> Unit Economics (10 Paket)
        </button>
        <button
          type="button"
          className={`button ${activeTab === 'GATEWAYS' ? 'primary' : 'secondary'}`}
          onClick={() => setActiveTab('GATEWAYS')}
        >
          <Scale size={14} /> Komparasi Gateway
        </button>
        <button
          type="button"
          className={`button ${activeTab === 'BREAK_EVEN' ? 'primary' : 'secondary'}`}
          onClick={() => setActiveTab('BREAK_EVEN')}
        >
          <Sliders size={14} /> Simulasi Titik Impas
        </button>
      </div>

      {/* KPI Highlights (Visible on all tabs) */}
      <div className="metrics-grid">
        <article className="metric">
          <div className="metric-top">
            <span>Harga Rata-rata Paket</span>
            <span className="metric-icon blue"><TrendingUp size={18} /></span>
          </div>
          <strong>{rupiah(averageVoucherPrice)}</strong>
          <p><span className="badge badge-configured">CONFIGURED</span> 10 Paket BOT BiConnect</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Rata-rata Margin per Unit</span>
            <span className="metric-icon teal"><TrendingUp size={18} /></span>
          </div>
          <strong style={{ color: '#0d9488' }}>{rupiah(averageVoucherMargin)}</strong>
          <p><span className="badge badge-estimated">ESTIMATED</span> Setelah MDR {selectedGateway} &amp; BW</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Estimasi Break-Even Bulanan</span>
            <span className="metric-icon amber"><PieChart size={18} /></span>
          </div>
          <strong style={{ color: '#d97706' }}>{breakEvenUnits} voucher</strong>
          <p><span className="badge badge-simulated">SIMULATED</span> Target volume menutup biaya tetap</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Biaya Tetap Bulanan</span>
            <span className="metric-icon violet"><Wifi size={18} /></span>
          </div>
          <strong>{rupiah(fixedCostInput)}</strong>
          <p><span className="badge badge-required">REQUIRED_INPUT</span> Starlink + Listrik + Lokasi</p>
        </article>
      </div>

      {/* TAB 1: SUMMARY */}
      {activeTab === 'SUMMARY' && (
        <section className="panel space-y-4">
          <div className="panel-heading">
            <div>
              <h2>Ikhtisar Kinerja &amp; Prinsip Finansial BiConnect</h2>
              <p>Rangkuman profitabilitas dan perbandingan skenario penetapan harga hotspot desa</p>
            </div>
            <Badge value="RINGKASAN EKSEKUTIF" />
          </div>

          <div className="device-metrics" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
            <div>
              <dt>Total Nilai Katalog</dt>
              <dd>{rupiah(totalCatalogRevenue)}</dd>
              <small>Akumulasi 10 paket resmi</small>
            </div>
            <div>
              <dt>Rasio Margin Terendah</dt>
              <dd>
                {Math.min(
                  ...activeCatalog.map((p) => {
                    const fee = calculateGatewayFee(p.price, selectedGateway)
                    const bw = p.quotaGb * estGbCostInput
                    return Math.round(((p.price - fee - bw) / p.price) * 100)
                  }),
                )}%
              </dd>
              <small>Pada paket kuota besar</small>
            </div>
            <div>
              <dt>Rasio Margin Tertinggi</dt>
              <dd>
                {Math.max(
                  ...activeCatalog.map((p) => {
                    const fee = calculateGatewayFee(p.price, selectedGateway)
                    const bw = p.quotaGb * estGbCostInput
                    return Math.round(((p.price - fee - bw) / p.price) * 100)
                  }),
                )}%
              </dd>
              <small>Pada paket jangka pendek (tiket kecil)</small>
            </div>
            <div>
              <dt>Gateway Paling Efisien</dt>
              <dd>DOKU QRIS</dd>
              <small>Fee 0.7% tanpa biaya tetap</small>
            </div>
          </div>

          <div className="info-banner" style={{ background: '#f8fafc', border: '1px solid #e2e8f0' }}>
            <Info size={18} style={{ color: '#64748b' }} />
            <p style={{ margin: 0, fontSize: 13, color: '#334155' }}>
              <strong>Prinsip Bisnis Kunci:</strong> Paket tiket kecil (Rp 5.000 s/d Rp 20.000) menghasilkan kontribusi
              margin persentase tertinggi (&gt;80%) namun sensitif terhadap biaya flat gateway. Penggunaan Mayar API v2
              dengan biaya flat Rp 1.500 per invoice membebani tiket Rp 5.000 hingga 31.5% dari omzet. Karena itu, transaksi
              di bawah Rp 50.000 diarahkan ke DOKU QRIS.
            </p>
          </div>
        </section>
      )}

      {/* TAB 2: ASSUMPTIONS & REGULATORY */}
      {activeTab === 'ASSUMPTIONS' && (
        <section className="panel space-y-4">
          <div className="panel-heading">
            <div>
              <h2>Asumsi Biaya, Metodologi &amp; Kepatuhan Regulator</h2>
              <p>Rincian batas toleransi parameter finansial dan batasan izin komersial</p>
            </div>
            <Badge value="METODOLOGI AUDIT" />
          </div>

          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Kategori Parameter</th>
                  <th>Nilai Asumsi</th>
                  <th>Label Provenance</th>
                  <th>Justifikasi &amp; Sumber Data</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td><strong>Katalog Paket Resmi (10 BOT)</strong></td>
                  <td>Rp 5.000 s/d Rp 200.000</td>
                  <td><span className="badge badge-configured">CONFIGURED</span></td>
                  <td>Tercantum di <code>backend/app/domain/packages.py</code> dan live Ruijie Cloud AP.</td>
                </tr>
                <tr>
                  <td><strong>Tarif BOT_30HARI_150GB_1HP</strong></td>
                  <td>Rp 35.000 (Harga saat ini sesuai keputusan M57)</td>
                  <td><span className="badge badge-configured">CONFIGURED</span></td>
                  <td>
                    Harga M57 menggantikan asumsi operasional M27 sebesar Rp 135.000. Snapshot pesanan historis tetap
                    menggunakan harga saat pembelian; pemodelan sensitivitas dapat disimulasikan pada tab simulasi.
                  </td>
                </tr>
                <tr>
                  <td><strong>Biaya Bandwidth per GB</strong></td>
                  <td>Rp {estGbCostInput} / GB</td>
                  <td><span className="badge badge-estimated">ESTIMATED</span></td>
                  <td>Estimasi biaya variabel kapasitas satelit Starlink pada utilisasi 500-1.000 GB/bulan.</td>
                </tr>
                <tr>
                  <td><strong>Biaya Operasional Tetap</strong></td>
                  <td>{rupiah(fixedCostInput)} / bulan</td>
                  <td><span className="badge badge-required">REQUIRED_INPUT</span></td>
                  <td>Tagihan bulanan Starlink (Rp 1,5 jt) + Listrik PLN + Sewa tiang/lokasi hotspot.</td>
                </tr>
                <tr>
                  <td><strong>Fee DOKU Checkout QRIS</strong></td>
                  <td>0.7% MDR standar</td>
                  <td><span className="badge badge-configured">CONFIGURED</span></td>
                  <td>Sesuai standar QRIS Bank Indonesia (MDR reguler usaha mikro/kecil).</td>
                </tr>
                <tr>
                  <td><strong>Fee Mayar API v2 Invoice</strong></td>
                  <td>1.5% + Rp 1.500 flat</td>
                  <td><span className="badge badge-configured">CONFIGURED</span></td>
                  <td>Sesuai dokumentasi resmi Mayar API v2 (docs.mayar.id).</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Legal & Regulatory Notice */}
          <div className="info-banner" style={{ borderLeft: '4px solid #ef4444', background: '#fef2f2' }}>
            <ShieldAlert size={20} style={{ color: '#dc2626', flexShrink: 0 }} />
            <div>
              <strong style={{ color: '#991b1b', display: 'block', marginBottom: 2 }}>
                PERINGATAN REGULATOR &amp; LEGALITAS TELEKOMUNIKASI (KOMINFO / STARLINK)
              </strong>
              <p style={{ color: '#7f1d1d', margin: 0, fontSize: 13 }}>
                BiConnect saat ini beroperasi dalam mode <code>STOP_SALE=true</code> dan <code>MOCK</code>. Penjualan kembali
                (reselling) bandwidth internet publik di Indonesia diwajibkan memiliki izin resmi ISP atau kemitraan Jual
                Kembali Jasa Telekomunikasi resmi berizin Kominfo. Koneksi Starlink personal tidak diizinkan untuk dikomersialisasikan
                tanpa izin sektoral. Pemodelan finansial ini merupakan estimasi kelayakan internal dan bukan pengesahan izin komersial.
              </p>
            </div>
          </div>
        </section>
      )}

      {/* TAB 3: UNIT ECONOMICS (10 PACKAGES) */}
      {activeTab === 'UNIT_ECONOMICS' && (
        <section className="panel space-y-4">
          <div className="panel-heading">
            <div>
              <h2>Tabel Unit Economics &amp; Margin Per Paket (10 Paket BOT Resmi)</h2>
              <p>Rincian harga resmi, potongan gateway {selectedGateway}, biaya kuota estimasi, dan margin bersih</p>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <button type="button" className="button secondary" onClick={exportCsv}>
                <Download size={14} /> Unduh CSV
              </button>
              <span className="count-pill">10 Paket Resmi</span>
            </div>
          </div>

          <div className="table-scroll">
            <table className="financial-table">
              <thead>
                <tr>
                  <th>Paket</th>
                  <th>Kuota / Durasi</th>
                  <th style={{ textAlign: 'right' }}>Harga Resmi</th>
                  <th style={{ textAlign: 'right' }}>Harga / GB</th>
                  <th style={{ textAlign: 'right' }}>Biaya MDR ({selectedGateway})</th>
                  <th style={{ textAlign: 'right' }}>Est. Biaya BW</th>
                  <th style={{ textAlign: 'right' }}>Margin Bersih</th>
                  <th style={{ textAlign: 'center' }}>Margin %</th>
                  <th style={{ textAlign: 'center' }}>Target Break-Even</th>
                </tr>
              </thead>
              <tbody>
                {activeCatalog.map((pkg) => {
                  const fee = calculateGatewayFee(pkg.price, selectedGateway)
                  const bwCost = pkg.quotaGb * estGbCostInput
                  const netMargin = pkg.price - fee - bwCost
                  const marginPct = Math.round((netMargin / pkg.price) * 100)
                  const costPerGb = Math.round(pkg.price / pkg.quotaGb)
                  const pkgBreakEven = netMargin > 0 ? Math.ceil(fixedCostInput / netMargin) : '—'

                  return (
                    <tr key={pkg.code}>
                      <td>
                        <strong>{pkg.name}</strong>
                        <small className="mono">{pkg.code}</small>
                        {pkg.isPromoTariff && (
                          <span
                            className="badge badge-warning"
                            style={{ display: 'inline-block', marginTop: 2, fontSize: 10 }}
                          >
                            PROMO KOMUNITAS
                          </span>
                        )}
                      </td>
                      <td>
                        {pkg.quotaGb} GB / {pkg.durationHours < 24 ? `${pkg.durationHours} Jam` : `${pkg.durationHours / 24} Hari`}
                        <small>{pkg.maxDevices} HP · {pkg.speedMbps} Mbps</small>
                      </td>
                      <td className="amount" style={{ textAlign: 'right' }}>
                        {rupiah(pkg.price)}
                      </td>
                      <td className="mono" style={{ textAlign: 'right', color: '#64748b' }}>
                        {rupiah(costPerGb)}/GB
                      </td>
                      <td className="amount" style={{ textAlign: 'right', color: '#dc2626' }}>
                        - {rupiah(fee)}
                      </td>
                      <td className="amount" style={{ textAlign: 'right', color: '#ea580c' }}>
                        - {rupiah(bwCost)}
                      </td>
                      <td
                        className="amount"
                        style={{ textAlign: 'right', fontWeight: 'bold', color: netMargin > 0 ? '#059669' : '#dc2626' }}
                      >
                        {rupiah(netMargin)}
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <span className={`margin-badge ${marginPct >= 70 ? 'high' : marginPct >= 50 ? 'medium' : 'low'}`}>
                          {marginPct}%
                        </span>
                      </td>
                      <td style={{ textAlign: 'center', fontWeight: '600' }}>
                        {typeof pkgBreakEven === 'number' ? `${pkgBreakEven} unit` : pkgBreakEven}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* TAB 4: PAYMENT GATEWAYS COMPARISON */}
      {activeTab === 'GATEWAYS' && (
        <section className="panel space-y-4">
          <div className="panel-heading">
            <div>
              <h2>Perbandingan Biaya Transaksi Antar-Gateway Pembayaran</h2>
              <p>Simulasi potongan nominal untuk DOKU QRIS (0.7%) vs. Mayar (1.5% + Rp 1.500) vs. Midtrans (0.7%)</p>
            </div>
            <Badge value="AUDIT KOMPARASI MDR" />
          </div>

          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Nominal Voucher</th>
                  <th style={{ textAlign: 'right' }}>DOKU QRIS (0.7%)</th>
                  <th style={{ textAlign: 'right' }}>Mayar (1.5% + Rp 1.500)</th>
                  <th style={{ textAlign: 'right' }}>Selisih Biaya</th>
                  <th>Rekomendasi Kebijakan Gateway</th>
                </tr>
              </thead>
              <tbody>
                {[5000, 10000, 20000, 30000, 50000, 80000, 100000, 135000, 150000, 200000].map((nominal) => {
                  const dokuFee = Math.round(nominal * 0.007)
                  const mayarFee = Math.round(nominal * 0.015 + 1500)
                  const diff = mayarFee - dokuFee

                  return (
                    <tr key={nominal}>
                      <td className="amount"><strong>{rupiah(nominal)}</strong></td>
                      <td className="amount" style={{ textAlign: 'right', color: '#059669' }}>
                        {rupiah(dokuFee)} ({((dokuFee / nominal) * 100).toFixed(1)}%)
                      </td>
                      <td className="amount" style={{ textAlign: 'right', color: '#d97706' }}>
                        {rupiah(mayarFee)} ({((mayarFee / nominal) * 100).toFixed(1)}%)
                      </td>
                      <td className="amount" style={{ textAlign: 'right', color: diff > 0 ? '#dc2626' : '#059669' }}>
                        + {rupiah(diff)} ({((diff / nominal) * 100).toFixed(1)}% lebih tinggi di Mayar)
                      </td>
                      <td>
                        {nominal <= 30000 ? (
                          <span className="badge badge-warning">
                            Wajib DOKU QRIS (Fee flat Mayar menggerus laba tiket kecil)
                          </span>
                        ) : (
                          <span className="badge badge-success">
                            DOKU / Mayar Optimal (Invoice Mayar cocok untuk nominal besar)
                          </span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* TAB 5: BREAK-EVEN & SENSITIVITY SIMULATOR */}
      {activeTab === 'BREAK_EVEN' && (
        <section className="panel space-y-4">
          <div className="panel-heading">
            <div>
              <h2>Simulasi Sensitivitas Biaya &amp; Titik Impas (Break-Even)</h2>
              <p>Sesuaikan biaya bulanan, asumsi biaya kuota, dan bandingkan dampak harga promo 150 GB</p>
            </div>
            <Badge value="KALKULATOR INTERAKTIF" />
          </div>

          <div className="financial-params-grid">
            <label htmlFor={fixedCostInputId}>
              <span className="param-label">
                Biaya Tetap Bulanan (Fixed Cost)
                <span className="tag-required">REQUIRED_INPUT</span>
              </span>
              <div className="input-group">
                <span className="input-prefix">Rp</span>
                <input
                  id={fixedCostInputId}
                  type="number"
                  min="0"
                  step="100000"
                  value={fixedCostInput}
                  onChange={(e) => setFixedCostInput(Math.max(0, parseInt(e.target.value) || 0))}
                />
              </div>
              <small>Benchmark: Starlink + Listrik + Sewa (~Rp 2,5 jt / bulan)</small>
            </label>

            <label htmlFor={estGbCostInputId}>
              <span className="param-label">
                Biaya Bandwidth per GB
                <span className="tag-estimated">ESTIMATED</span>
              </span>
              <div className="input-group">
                <span className="input-prefix">Rp</span>
                <input
                  id={estGbCostInputId}
                  type="number"
                  min="50"
                  max="2000"
                  step="50"
                  value={estGbCostInput}
                  onChange={(e) => setEstGbCostInput(Math.max(50, parseInt(e.target.value) || 300))}
                />
              </div>
              <small>Rentang realistis: Rp 200 - Rp 500 / GB pada utilisasi tinggi</small>
            </label>

            <label htmlFor={promoPriceInputId}>
              <span className="param-label">
                Sensitivitas Harga Paket 150 GB 1 HP
                <span className="tag-simulated">SIMULATED</span>
              </span>
              <div className="input-group">
                <span className="input-prefix">Rp</span>
                <input
                  id={promoPriceInputId}
                  type="number"
                  min="10000"
                  max="200000"
                  step="5000"
                  value={promo150GbPrice}
                  onChange={(e) => setPromo150GbPrice(Math.max(10000, parseInt(e.target.value) || 35000))}
                />
              </div>
              <small>Harga saat ini sesuai M57: Rp 35.000 | Asumsi operasional M27 sebelumnya: Rp 135.000</small>
            </label>
          </div>

          {/* Interactive Gateway Switcher */}
          <div style={{ marginTop: 16 }}>
            <span className="param-label" id="sim-gateway-label" style={{ display: 'block', marginBottom: 6 }}>
              Pilih Gateway untuk Menghitung Margin:
            </span>
            <div className="gateway-toggle-buttons" role="group" aria-labelledby="sim-gateway-label">
              <button
                type="button"
                className={`button ${selectedGateway === 'DOKU' ? 'primary' : 'secondary'}`}
                onClick={() => setSelectedGateway('DOKU')}
              >
                DOKU QRIS (0.7%)
              </button>
              <button
                type="button"
                className={`button ${selectedGateway === 'MAYAR' ? 'primary' : 'secondary'}`}
                onClick={() => setSelectedGateway('MAYAR')}
              >
                Mayar (1.5% + Rp 1.500)
              </button>
              <button
                type="button"
                className={`button ${selectedGateway === 'MIDTRANS' ? 'primary' : 'secondary'}`}
                onClick={() => setSelectedGateway('MIDTRANS')}
              >
                Midtrans (0.7%)
              </button>
            </div>
          </div>

          <div className="device-metrics" style={{ marginTop: 16 }}>
            <div>
              <dt>Rata-rata Margin Bersih</dt>
              <dd style={{ color: '#0d9488' }}>{rupiah(averageVoucherMargin)}</dd>
              <small>Per voucher terjual</small>
            </div>
            <div>
              <dt>Target Volume Break-Even</dt>
              <dd style={{ color: '#d97706' }}>{breakEvenUnits} voucher</dd>
              <small>Untuk mencapai titik impas</small>
            </div>
            <div>
              <dt>Rata-rata Penjualan Harian</dt>
              <dd>{Math.ceil(breakEvenUnits / 30)} voucher / hari</dd>
              <small>Target minimum harian</small>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
