import { useId, useState } from 'react'
import {
  Calculator,
  DollarSign,
  PieChart,
  ShieldAlert,
  TrendingUp,
  Wifi,
} from 'lucide-react'
import { rupiah } from '../lib/format'
import { Badge } from './UI'

interface PackageEco {
  code: string
  name: string
  price: number
  quotaGb: number
  durationHours: number
  speedMbps: number
  maxDevices: number
  estBandwidthCost: number // IDR estimated cost of bandwidth consumed
}

const BOT_CATALOG: PackageEco[] = [
  { code: 'BOT_8JAM_2GB', name: '8 Jam · 2 GB', price: 5000, quotaGb: 2, durationHours: 8, speedMbps: 5, maxDevices: 1, estBandwidthCost: 600 },
  { code: 'BOT_1HARI_5GB', name: '1 Hari · 5 GB', price: 10000, quotaGb: 5, durationHours: 24, speedMbps: 5, maxDevices: 1, estBandwidthCost: 1500 },
  { code: 'BOT_3HARI_15GB', name: '3 Hari · 15 GB', price: 20000, quotaGb: 15, durationHours: 72, speedMbps: 5, maxDevices: 1, estBandwidthCost: 4500 },
  { code: 'BOT_7HARI_30GB', name: '7 Hari · 30 GB', price: 40000, quotaGb: 30, durationHours: 168, speedMbps: 5, maxDevices: 1, estBandwidthCost: 9000 },
  { code: 'BOT_14HARI_50GB', name: '14 Hari · 50 GB', price: 70000, quotaGb: 50, durationHours: 336, speedMbps: 5, maxDevices: 1, estBandwidthCost: 15000 },
  { code: 'BOT_30HARI_80GB', name: '30 Hari · 80 GB', price: 100000, quotaGb: 80, durationHours: 720, speedMbps: 5, maxDevices: 1, estBandwidthCost: 24000 },
  { code: 'BOT_30HARI_100GB', name: '30 Hari · 100 GB', price: 120000, quotaGb: 100, durationHours: 720, speedMbps: 5, maxDevices: 1, estBandwidthCost: 30000 },
  { code: 'BOT_30HARI_150GB_1HP', name: '30 Hari · 150 GB (1 HP)', price: 150000, quotaGb: 150, durationHours: 720, speedMbps: 5, maxDevices: 1, estBandwidthCost: 45000 },
  { code: 'BOT_30HARI_150GB_2HP', name: '30 Hari · 150 GB (2 HP)', price: 160000, quotaGb: 150, durationHours: 720, speedMbps: 5, maxDevices: 2, estBandwidthCost: 45000 },
  { code: 'BOT_30HARI_200GB_3HP', name: '30 Hari · 200 GB (3 HP)', price: 200000, quotaGb: 200, durationHours: 720, speedMbps: 5, maxDevices: 3, estBandwidthCost: 60000 },
]

export function FinancialAnalysis() {
  const [fixedCostInput, setFixedCostInput] = useState<number>(2500000) // Default benchmark: Rp 2.500.000 / bln
  const [estGbCostInput, setEstGbCostInput] = useState<number>(300) // Default estimated bandwidth cost Rp 300 / GB
  const [selectedGateway, setSelectedGateway] = useState<'DOKU' | 'MAYAR' | 'MIDTRANS'>('DOKU')
  const fixedCostInputId = useId()
  const estGbCostInputId = useId()

  // Gateway fee calculation
  function calculateGatewayFee(price: number, gateway: 'DOKU' | 'MAYAR' | 'MIDTRANS') {
    switch (gateway) {
      case 'DOKU':
        // DOKU QRIS: 0.7% MDR standard
        return Math.round(price * 0.007)
      case 'MAYAR':
        // Mayar: 1.5% + Rp 1.500 flat fee
        return Math.round(price * 0.015 + 1500)
      case 'MIDTRANS':
        // Midtrans QRIS: 0.7% standard
        return Math.round(price * 0.007)
      default:
        return 0
    }
  }

  // Blended average calculation
  const totalCatalogRevenue = BOT_CATALOG.reduce((acc, p) => acc + p.price, 0)
  const averageVoucherPrice = Math.round(totalCatalogRevenue / BOT_CATALOG.length)
  const averageVoucherMargin = Math.round(
    BOT_CATALOG.reduce((acc, p) => {
      const fee = calculateGatewayFee(p.price, selectedGateway)
      const bwCost = p.quotaGb * estGbCostInput
      return acc + (p.price - fee - bwCost)
    }, 0) / BOT_CATALOG.length,
  )

  const breakEvenUnits = averageVoucherMargin > 0 ? Math.ceil(fixedCostInput / averageVoucherMargin) : 0

  return (
    <div className="financial-analysis-container space-y-6">
      {/* Top Banner Notice */}
      <div className="info-banner" style={{ borderLeft: '4px solid #3b82f6', background: '#eff6ff' }}>
        <Calculator size={20} style={{ color: '#2563eb', flexShrink: 0 }} />
        <div>
          <strong style={{ color: '#1e40af', display: 'block', marginBottom: 2 }}>
            ANALISIS HARGA, MARGIN UNIT &amp; KELAYAKAN FINANSIAL OPERASIONAL
          </strong>
          <p style={{ color: '#1e3a8a', margin: 0 }}>
            Modul read-only untuk mengevaluasi kelayakan ekonomi 10 paket BOT, perbandingan potongan gateway pembayaran,
            biaya per GB, dan estimasi titik impas (break-even). Data bertanda <code>CONFIGURED</code> berasal dari katalog resmi;
            data <code>ESTIMATED</code> menggunakan asumsi industri; dan biaya operasional aktual ditandai <code>REQUIRED_INPUT</code>.
          </p>
        </div>
      </div>

      {/* KPI Highlights */}
      <div className="metrics-grid">
        <article className="metric">
          <div className="metric-top">
            <span>Harga Rata-rata Paket</span>
            <span className="metric-icon blue"><DollarSign size={18} /></span>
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
          <p><span className="badge badge-simulated">SIMULATED</span> Berdasarkan biaya tetap bulanan</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Biaya Starlink &amp; Listrik</span>
            <span className="metric-icon violet"><Wifi size={18} /></span>
          </div>
          <strong>{rupiah(fixedCostInput)}</strong>
          <p><span className="badge badge-required">REQUIRED_INPUT</span> Parameter operasional bulanan</p>
        </article>
      </div>

      {/* Configuration & Simulation Inputs */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Parameter Biaya &amp; Model Gateway</h2>
            <p>Sesuaikan asumsi biaya tetap bulanan dan pilih gateway pembayaran untuk menghitung margin bersih</p>
          </div>
          <Badge value="SIMULASI READ-ONLY" />
        </div>

        <div className="financial-params-grid">
          <label htmlFor={fixedCostInputId}>
            <span className="param-label">
              Biaya Tetap Bulanan (Starlink + Listrik + Sewa)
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
            <small>Benchmark: Starlink Residensial/Bisnis + Listrik (~Rp 2,5 jt/bln)</small>
          </label>

          <label htmlFor={estGbCostInputId}>
            <span className="param-label">
              Asumsi Biaya Bandwidth per GB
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
            <small>Estimasi: Rp 200 - Rp 500 / GB pada utilisasi Starlink tinggi</small>
          </label>

          <div>
            <span className="param-label" id="gateway-selection-label">
              Gateway Pembayaran Aktif
              <span className="tag-configured">CONFIGURED</span>
            </span>
            <div className="gateway-toggle-buttons" role="group" aria-labelledby="gateway-selection-label">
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
            <small>
              {selectedGateway === 'DOKU' && 'DOKU Checkout QRIS: Biaya 0.7% per transaksi terverifikasi.'}
              {selectedGateway === 'MAYAR' && 'Mayar API v2 Invoice: Biaya 1.5% + Rp 1.500 flat fee per invoice.'}
              {selectedGateway === 'MIDTRANS' && 'Midtrans Core QRIS: Biaya 0.7% MDR.'}
            </small>
          </div>
        </div>
      </section>

      {/* 10-Package Unit Economics Table */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Tabel Margin Unit &amp; Biaya per GB (10 Paket BOT)</h2>
            <p>Rincian harga resmi, potongan gateway {selectedGateway}, biaya kuota estimasi, dan kontribusi laba per voucher</p>
          </div>
          <span className="count-pill">10 Paket Resmi</span>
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
                <th style={{ textAlign: 'center' }}>Break-Even Saja</th>
              </tr>
            </thead>
            <tbody>
              {BOT_CATALOG.map((pkg) => {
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
                    <td className="amount" style={{ textAlign: 'right', fontWeight: 'bold', color: netMargin > 0 ? '#059669' : '#dc2626' }}>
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

      {/* Gateway Fee Comparison Table */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Perbandingan Biaya Transaksi Antar-Gateway</h2>
            <p>Simulasi potongan nominal untuk DOKU QRIS (0.7%) vs. Mayar (1.5% + Rp 1.500) vs. Tunai</p>
          </div>
          <Badge value="AUDIT KOMPARASI" />
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Harga Paket</th>
                <th style={{ textAlign: 'right' }}>DOKU QRIS (0.7%)</th>
                <th style={{ textAlign: 'right' }}>Mayar (1.5% + Rp 1.500)</th>
                <th style={{ textAlign: 'right' }}>Selisih per Transaksi</th>
                <th>Rekomendasi Rute Transaksi</th>
              </tr>
            </thead>
            <tbody>
              {[5000, 10000, 20000, 40000, 70000, 100000, 150000, 200000].map((nominal) => {
                const dokuFee = Math.round(nominal * 0.007)
                const mayarFee = Math.round(nominal * 0.015 + 1500)
                const diff = mayarFee - dokuFee

                return (
                  <tr key={nominal}>
                    <td className="amount">{rupiah(nominal)}</td>
                    <td className="amount" style={{ textAlign: 'right', color: '#059669' }}>
                      {rupiah(dokuFee)} ({((dokuFee / nominal) * 100).toFixed(1)}%)
                    </td>
                    <td className="amount" style={{ textAlign: 'right', color: '#d97706' }}>
                      {rupiah(mayarFee)} ({((mayarFee / nominal) * 100).toFixed(1)}%)
                    </td>
                    <td className="amount" style={{ textAlign: 'right', color: diff > 0 ? '#dc2626' : '#059669' }}>
                      + {rupiah(diff)} ({((diff / nominal) * 100).toFixed(1)}% lebih mahal di Mayar)
                    </td>
                    <td>
                      {nominal <= 20000 ? (
                        <span className="badge badge-warning">DOKU QRIS Disarankan (Fee flat Mayar terlalu tinggi pada tiket kecil)</span>
                      ) : (
                        <span className="badge badge-success">DOKU / Mayar Seimbang (Invoice Mayar cocok untuk tiket besar)</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Legal & Regulatory Notice */}
      <div className="info-banner" style={{ borderLeft: '4px solid #ef4444', background: '#fef2f2' }}>
        <ShieldAlert size={20} style={{ color: '#dc2626', flexShrink: 0 }} />
        <div>
          <strong style={{ color: '#991b1b', display: 'block', marginBottom: 2 }}>
            PERINGATAN REGULATOR &amp; LEGALITAS TELEKOMUNIKASI (KOMINFO / STARLINK)
          </strong>
          <p style={{ color: '#7f1d1d', margin: 0, fontSize: '0.85rem' }}>
            BiConnect saat ini beroperasi dalam mode MOCK &amp; STOP-SALE. Penjualan kembali (reselling) bandwidth Starlink kepada publik
            tunduk pada regulasi izin ISP / Jual Kembali Jasa Telekomunikasi di Indonesia (UU Cipta Kerja &amp; Peraturan Menkominfo).
            Analisis finansial di atas bersifat proyeksi internal teknis dan BUKAN pengesahan kelayakan izin komersial.
          </p>
        </div>
      </div>
    </div>
  )
}
