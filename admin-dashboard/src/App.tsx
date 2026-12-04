import { Communications } from './components/Communications'
import { WhatsAppSimulator } from './components/WhatsAppSimulator'
import { MacRequests } from './components/MacRequests'
import { NetworkIntelligence } from './components/NetworkIntelligence'
import { NetworkAiController } from './components/NetworkAiController'
import { Operations } from './components/Operations'
import { OpsMonitoring } from './components/OpsMonitoring'
import { RealInventory } from './components/RealInventory'
import { FinancialAnalysis } from './components/FinancialAnalysis'
import { useEffect, useState, type FormEvent } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  Calculator,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  Database,
  LayoutDashboard,
  ListOrdered,
  Lock,
  LockKeyhole,
  LogOut,
  Menu,
  MessageSquare,
  Package as PackageIcon,
  RefreshCw,
  Search,
  Settings as SettingsIcon,
  ShieldCheck,
  Ticket,
  Wifi,
  X,
} from 'lucide-react'
import { ContractError } from './lib/contracts'
import type { DeviceSnapshot } from './lib/types'
import { sourceLabel } from './lib/devices'
import { ApiError, clearCredentials, get, setCredentials } from './lib/api'
import { dateTime, rupiah, shortId } from './lib/format'
import { associationLabel, deviceStatusLabel, inventoryStatusLabel, maskMac } from './lib/devices'
import type { Detail, Order, Package, Page, Payment, Settings, Summary, Voucher } from './lib/types'
import { Badge, CopyButton, Empty, ErrorState, Loading, Modal } from './components/UI'

type Section =
  | 'overview'
  | 'orders'
  | 'payments'
  | 'real_inventory'
  | 'vouchers'
  | 'network_ai'
  | 'intelligence'
  | 'ruijie'
  | 'whatsapp_simulator'
  | 'communications'
  | 'mac'
  | 'financial_analysis'
  | 'ops_monitoring'
  | 'operations'
  | 'packages'
  | 'settings'

interface NavItem {
  id: Section
  label: string
  icon: typeof LayoutDashboard
  category: 'OPERASIONAL UTAMA' | 'JARINGAN & OTOMASI' | 'KOMUNIKASI & SIMULASI' | 'ANALISIS & SISTEM'
}

const navigation: readonly NavItem[] = [
  // Operasional Utama
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, category: 'OPERASIONAL UTAMA' },
  { id: 'orders', label: 'Pesanan', icon: ListOrdered, category: 'OPERASIONAL UTAMA' },
  { id: 'payments', label: 'Pembayaran', icon: CreditCard, category: 'OPERASIONAL UTAMA' },
  { id: 'real_inventory', label: 'Real Inventory', icon: Database, category: 'OPERASIONAL UTAMA' },
  { id: 'vouchers', label: 'Voucher Hotspot', icon: Ticket, category: 'OPERASIONAL UTAMA' },

  // Jaringan & Otomasi
  { id: 'network_ai', label: 'AI Network Controller', icon: Activity, category: 'JARINGAN & OTOMASI' },
  { id: 'intelligence', label: 'Network Intelligence', icon: Wifi, category: 'JARINGAN & OTOMASI' },
  { id: 'ruijie', label: 'Ruijie Readiness', icon: Wifi, category: 'JARINGAN & OTOMASI' },

  // Komunikasi & Simulasi
  { id: 'whatsapp_simulator', label: 'WhatsApp Simulator', icon: MessageSquare, category: 'KOMUNIKASI & SIMULASI' },
  { id: 'communications', label: 'WhatsApp & Pelanggan', icon: Activity, category: 'KOMUNIKASI & SIMULASI' },
  { id: 'mac', label: 'Permohonan MAC', icon: ShieldCheck, category: 'KOMUNIKASI & SIMULASI' },

  // Analisis & Sistem
  { id: 'financial_analysis', label: 'Analisis Finansial', icon: Calculator, category: 'ANALISIS & SISTEM' },
  { id: 'ops_monitoring', label: 'DOKU, Refund & Alert', icon: AlertTriangle, category: 'ANALISIS & SISTEM' },
  { id: 'operations', label: 'Operasi Voucher', icon: Activity, category: 'ANALISIS & SISTEM' },
  { id: 'packages', label: 'Paket Internet', icon: PackageIcon, category: 'ANALISIS & SISTEM' },
  { id: 'settings', label: 'Pengaturan', icon: SettingsIcon, category: 'ANALISIS & SISTEM' },
] as const

function useResource<T>(path: string, refresh: number) {
  const [state, setState] = useState<{ data?: T; loading: boolean; error?: string }>({ loading: true })
  useEffect(() => {
    const controller = new AbortController()
    setState({ loading: true })
    get<T>(path, controller.signal)
      .then((data) => setState({ data, loading: false }))
      .catch((error) => {
        if (controller.signal.aborted) return
        if (error instanceof ApiError && error.status === 401) window.dispatchEvent(new Event('admin-unauthorized'))
        setState({
          loading: false,
          error:
            error instanceof ApiError || error instanceof ContractError
              ? error.message
              : 'Tidak dapat terhubung ke backend lokal.',
        })
      })
    return () => controller.abort()
  }, [path, refresh])
  return state
}

function Login({ done }: { done: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function login(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      setCredentials(username, password)
      const user = await get<{ role: string; read_only: boolean }>('/me')
      if (user.role !== 'administrator' || !user.read_only) throw new Error()
      setPassword('')
      done()
    } catch (error) {
      clearCredentials()
      setError(error instanceof ApiError ? error.message : 'Login tidak berhasil. Periksa backend dan konfigurasi admin.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="login-page">
      <div className="login-story">
        <div className="login-brand">
          <Wifi /> BiConnect<span>ADMIN</span>
        </div>
        <span className="eyebrow">RUANG KERJA PENGELOLA</span>
        <h1>
          Kenali aktivitas.<br />
          Kelola dengan<br />
          <span>lebih tenang.</span>
        </h1>
        <p>Pantau pesanan, pembayaran, dan kesiapan voucher hotspot dalam satu ruang kerja.</p>
        <div className="login-assurance">
          <ShieldCheck size={20} />
          <span>
            Data operasional dilindungi autentikasi backend.<br />
            Dashboard tahap ini hanya memiliki akses baca.
          </span>
        </div>
      </div>
      <div className="login-side">
        <form className="login-card" onSubmit={login}>
          <span className="login-lock">
            <LockKeyhole size={25} />
          </span>
          <span className="eyebrow">BICONNECT ADMIN</span>
          <h2>Selamat datang kembali.</h2>
          <p>Masuk dengan kredensial administrator yang dikonfigurasi pada backend lokal.</p>
          <label>
            Nama pengguna
            <input
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              required
              maxLength={64}
            />
          </label>
          <label>
            Password admin
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              maxLength={128}
            />
          </label>
          {error && (
            <p className="login-error" role="alert">
              {error}
            </p>
          )}
          <button className="button primary" disabled={busy}>
            {busy ? 'Memverifikasi…' : 'Masuk ke Dashboard'}
            <ArrowUpRight size={17} />
          </button>
          <span className="login-note">
            <LockKeyhole size={13} />
            Kredensial tidak disimpan di localStorage atau URL.
          </span>
        </form>
        <span className="local-caption">PRIVATE WORKSPACE · AKSES TERBATAS</span>
      </div>
    </div>
  )
}

function Chart({ summary }: { summary: Summary }) {
  if (!summary.chart.some((point) => point.orders || point.verified_payments))
    return (
      <Empty title="Belum ada transaksi pada periode ini">
        Grafik akan mengikuti data backend selama 14 hari terakhir.
      </Empty>
    )
  const max = Math.max(1, ...summary.chart.flatMap((p) => [p.orders, p.verified_payments]))
  const points = (field: 'orders' | 'verified_payments') =>
    summary.chart
      .map((p, i) => `${25 + (i * 650) / Math.max(summary.chart.length - 1, 1)},${190 - (p[field] / max) * 150}`)
      .join(' ')
  return (
    <>
      <svg
        className="transaction-chart"
        viewBox="0 0 700 220"
        role="img"
        aria-label="Grafik jumlah pesanan dan pembayaran terverifikasi, termasuk mock dan sandbox"
      >
        <title>Jumlah transaksi 14 hari terakhir, zona waktu Asia/Jakarta</title>
        {[40, 90, 140, 190].map((y) => (
          <line key={y} x1="25" x2="675" y1={y} y2={y} stroke="#e2e8f0" strokeDasharray="4 5" />
        ))}
        <polyline points={points('orders')} fill="none" stroke="#2563eb" strokeWidth="2.5" strokeLinejoin="round" />
        <polyline
          points={points('verified_payments')}
          fill="none"
          stroke="#0d9488"
          strokeWidth="2"
          strokeDasharray="5 4"
        />
        {summary.chart.map((point, index) => (
          <g key={point.date}>
            <circle
              cx={25 + (index * 650) / Math.max(summary.chart.length - 1, 1)}
              cy={190 - (point.orders / max) * 150}
              r="3.5"
              fill="#2563eb"
            />
            <circle
              cx={25 + (index * 650) / Math.max(summary.chart.length - 1, 1)}
              cy={190 - (point.verified_payments / max) * 150}
              r="3"
              fill="#0d9488"
            />
          </g>
        ))}
      </svg>
      <div className="chart-dates">
        <span>{summary.chart[0]?.date}</span>
        <span>{summary.chart.at(-1)?.date}</span>
      </div>
      <details className="chart-access">
        <summary>Lihat data grafik</summary>
        <table>
          <thead>
            <tr>
              <th>Tanggal (WIB)</th>
              <th>Pesanan</th>
              <th>Pembayaran terverifikasi</th>
            </tr>
          </thead>
          <tbody>
            {summary.chart.map((p) => (
              <tr key={p.date}>
                <td>{p.date}</td>
                <td className="amount">{p.orders}</td>
                <td className="amount">{p.verified_payments}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  )
}

function Overview({ refresh, retry }: { refresh: number; retry: () => void }) {
  const state = useResource<Summary>('/overview', refresh)
  if (state.loading) return <Loading />
  if (!state.data) return <ErrorState message={state.error || 'Data tidak tersedia.'} retry={retry} />
  const data = state.data
  const metrics = [
    { label: 'Total pesanan', value: data.total_orders, note: 'Seluruh pesanan tercatat', icon: ListOrdered, tone: 'blue' },
    { label: 'Menunggu pembayaran', value: data.pending_orders, note: 'Status PENDING_PAYMENT', icon: Activity, tone: 'amber' },
    { label: 'Pembayaran terverifikasi', value: data.verified_payments, note: 'MOCK / SANDBOX, bukan uang nyata', icon: CheckCircle2, tone: 'teal' },
    { label: 'Pendapatan nyata terverifikasi', value: rupiah(data.real_revenue_idr), note: 'Provider production belum aktif', icon: CreditCard, tone: 'blue' },
    { label: 'Voucher mock dibuat', value: data.mock_vouchers, note: `${data.production_credential_records} record kredensial production terpisah`, icon: Ticket, tone: 'violet' },
    { label: 'Menunggu pengiriman mock', value: data.pending_deliveries, note: 'Tidak mengirim pesan WhatsApp nyata', icon: ArrowUpRight, tone: 'teal' },
  ]
  return (
    <>
      {/* Production Stop-Sale & Provenance Warning */}
      <div className="info-banner" style={{ borderLeft: '4px solid #ef4444', background: '#fef2f2' }}>
        <ShieldCheck size={20} style={{ color: '#dc2626', flexShrink: 0 }} />
        <div>
          <strong style={{ color: '#991b1b', display: 'block', marginBottom: 2 }}>
            SISTEM DALAM MODE MOCK &amp; STOP-SALE AKTIF (M27 RELEASE CANDIDATE)
          </strong>
          <p style={{ color: '#7f1d1d', margin: 0, fontSize: '0.85rem' }}>
            {sourceLabel((data as typeof data & { source?: string }).source)}. Penjualan komersial ke publik dinonaktifkan.
            Pendapatan nyata terkunci Rp 0. Transaksi pengujian menggunakan sandbox DOKU, API simulator, dan vault SQLite terisolasi.
          </p>
        </div>
      </div>

      <div className="metrics-grid">
        {metrics.map((item) => (
          <article className="metric" key={item.label}>
            <div className="metric-top">
              <span>{item.label}</span>
              <span className={`metric-icon ${item.tone}`}>
                <item.icon size={18} />
              </span>
            </div>
            <strong className="amount">{item.value}</strong>
            <p>{item.note}</p>
          </article>
        ))}
      </div>

      <div className="overview-grid">
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2>Aktivitas transaksi</h2>
              <p>14 hari terakhir · jumlah transaksi · WIB</p>
            </div>
            <div className="chart-legend">
              <span>Pesanan</span>
              <span>Terverifikasi</span>
            </div>
          </div>
          <Chart summary={data} />
        </section>

        <aside className="panel operation-note">
          <span className="note-icon">
            <ShieldCheck size={24} />
          </span>
          <h2>Angka yang dapat ditelusuri.</h2>
          <p>{data.revenue_note}</p>
          <div className="simulation-total">
            <span>Nilai pembayaran simulasi terverifikasi</span>
            <strong className="amount">{rupiah(data.simulation_revenue_idr)}</strong>
            <Badge value="MOCK / SANDBOX" />
          </div>
          <small>Diperbarui {dateTime(data.generated_at)} WIB</small>
        </aside>
      </div>

      <Records kind="orders" refresh={refresh} retry={retry} compact />
    </>
  )
}

function OrderDetail({ id, close }: { id: string; close: () => void }) {
  const [refresh, setRefresh] = useState(0)
  const state = useResource<Detail>('/orders/' + encodeURIComponent(id), refresh)
  return (
    <Modal title={'#' + shortId(id)} close={close}>
      {state.loading ? (
        <Loading />
      ) : !state.data ? (
        <ErrorState message={state.error || 'Detail tidak tersedia'} retry={() => setRefresh(refresh + 1)} />
      ) : (
        <>
          <dl className="detail-grid">
            <div>
              <dt>ID lengkap</dt>
              <dd className="mono">
                {state.data.id} <CopyButton text={state.data.id} label="Salin ID" />
              </dd>
            </div>
            <div>
              <dt>Paket</dt>
              <dd>{state.data.package_code}</dd>
            </div>
            <div>
              <dt>Nominal snapshot</dt>
              <dd className="amount">{rupiah(state.data.amount_idr)}</dd>
            </div>
            <div>
              <dt>Status saat ini</dt>
              <dd>
                <Badge value={state.data.status} />
              </dd>
            </div>
          </dl>
          {state.data.fulfillment && (
            <section aria-label="Pemenuhan simulasi">
              <h3>Pemenuhan SIMULASI</h3>
              <Badge value="MOCK" />
              <p>
                {state.data.fulfillment.requires_attention
                  ? 'Perlu pemeriksaan admin: proses belum selesai.'
                  : 'Status pemenuhan dari backend; bukan aktivasi Wi-Fi nyata.'}
              </p>
              <dl className="detail-grid">
                <div>
                  <dt>Alur</dt>
                  <dd>{state.data.fulfillment.flow}</dd>
                </div>
                <div>
                  <dt>Tahap</dt>
                  <dd>{state.data.fulfillment.stage}</dd>
                </div>
                <div>
                  <dt>Provisioning</dt>
                  <dd>{state.data.fulfillment.provisioning_status}</dd>
                </div>
                <div>
                  <dt>Pengiriman</dt>
                  <dd>{state.data.fulfillment.delivery_status}</dd>
                </div>
                {state.data.fulfillment.renewal_status && (
                  <div>
                    <dt>Perpanjangan</dt>
                    <dd>{state.data.fulfillment.renewal_status}</dd>
                  </div>
                )}
              </dl>
            </section>
          )}
          <h3>Pembayaran</h3>
          {state.data.payments.length ? (
            state.data.payments.map((p) => (
              <div className="detail-payment" key={p.id}>
                <Badge value={p.mode} />
                <strong>{p.provider}</strong>
                <Badge value={p.status} />
                <p>
                  {p.verified
                    ? 'Memiliki bukti event verifikasi tersimpan.'
                    : 'Belum memiliki bukti pembayaran sukses terverifikasi.'}
                </p>
                <span className="mono">{p.reference || 'Referensi belum tersedia'}</span>
              </div>
            ))
          ) : (
            <p className="muted">Belum ada payment intent.</p>
          )}
          <h3>Riwayat yang tercatat</h3>
          <p className="detail-disclaimer">{state.data.history_note}</p>
          <ol className="timeline">
            {state.data.history.map((event, index) => (
              <li key={index}>
                <span />
                <div>
                  <strong>{event.label}</strong>
                  <time>{dateTime(event.time)} WIB</time>
                  <small>{event.source}</small>
                </div>
              </li>
            ))}
          </ol>
        </>
      )}
    </Modal>
  )
}

function Records({
  kind,
  refresh,
  retry,
  compact = false,
}: {
  kind: 'orders' | 'payments' | 'vouchers'
  refresh: number
  retry: () => void
  compact?: boolean
}) {
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [provider, setProvider] = useState('')
  const [packageFilter, setPackageFilter] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [deviceVoucher, setDeviceVoucher] = useState<string | null>(null)
  const query = new URLSearchParams({ page: String(page), page_size: compact ? '5' : '10' })
  if (kind === 'vouchers') query.set('mode', provider || 'MOCK')
  if (q && kind !== 'vouchers') query.set('q', q)
  if (status && kind !== 'vouchers') query.set('status', status)
  if (provider && kind !== 'vouchers') query.set('provider', provider)
  if (packageFilter && kind === 'orders') query.set('package', packageFilter)
  const state = useResource<Page<Order | Payment | Voucher>>('/' + kind + '?' + query, refresh)
  const title = kind === 'orders' ? 'Pesanan' : kind === 'payments' ? 'Pembayaran' : 'Voucher hotspot'
  const statuses =
    kind === 'orders'
      ? [
          'PENDING_PAYMENT',
          'SETTLEMENT_VERIFICATION_PENDING',
          'PAID',
          'PROVISIONING',
          'COMPLETED',
          'FAILED',
          'CANCELLED',
          'EXPIRED',
        ]
      : ['PENDING', 'SETTLEMENT_VERIFICATION_PENDING', 'PAID', 'FAILED', 'EXPIRED', 'CANCELLED']

  return (
    <section className="panel records">
      <div className="panel-heading">
        <div>
          <h2>{compact ? 'Pesanan terbaru' : title}</h2>
          <p>
            {state.data && sourceLabel((state.data as typeof state.data & { source?: string }).source)}.{' '}
            {kind === 'vouchers'
              ? 'Metadata voucher tanpa password. Record production bukan bukti voucher aktif.'
              : 'Data langsung dari database backend.'}
          </p>
        </div>
        <span className="count-pill">{state.data?.total ?? '—'} record</span>
      </div>
      {!compact && kind !== 'vouchers' && (
        <form
          className="filters"
          onSubmit={(event) => {
            event.preventDefault()
            setPage(1)
            setQ(search)
          }}
        >
          <label className="search-input">
            <Search size={16} />
            <span className="sr-only">Cari ID atau paket</span>
            <input
              placeholder={kind === 'orders' ? 'Cari ID pesanan atau paket…' : 'Cari order atau referensi…'}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              maxLength={64}
            />
          </label>
          <button className="button secondary" type="submit">
            Cari
          </button>
          <label>
            <span className="sr-only">Filter status</span>
            <select
              value={status}
              onChange={(event) => {
                setStatus(event.target.value)
                setPage(1)
              }}
            >
              <option value="">Semua status</option>
              {statuses.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="sr-only">Filter provider</span>
            <select
              value={provider}
              onChange={(event) => {
                setProvider(event.target.value)
                setPage(1)
              }}
            >
              <option value="">Semua provider</option>
              <option value="doku_mock">DOKU Mock</option>
              <option value="mayar">Mayar API v2</option>
              <option value="midtrans_sandbox">Midtrans Sandbox</option>
            </select>
          </label>
          {kind === 'orders' && (
            <label>
              <span className="sr-only">Filter paket</span>
              <select
                value={packageFilter}
                onChange={(event) => {
                  setPackageFilter(event.target.value)
                  setPage(1)
                }}
              >
                <option value="">Semua paket</option>
                {[
                  'BOT_8JAM_2GB',
                  'BOT_1HARI_5GB',
                  'BOT_3HARI_15GB',
                  'BOT_7HARI_30GB',
                  'BOT_14HARI_50GB',
                  'BOT_30HARI_80GB',
                  'BOT_30HARI_100GB',
                  'BOT_30HARI_150GB_1HP',
                  'BOT_2AKUN_150GB',
                  'BOT_3AKUN_200GB',
                  'BOT_30HARI_150GB_2HP',
                  'BOT_30HARI_200GB_3HP',
                  '30HARI_80GB',
                  '14HARI_50GB',
                  '7HARI_25GB',
                  '3HARI_12GB',
                  '1HARI_5GB',
                  '8JAM_2GB',
                  '30HARI_140GB_2HP',
                  '30HARI_190GB_3HP',
                ].map((code) => (
                  <option key={code} value={code}>
                    {code}
                  </option>
                ))}
              </select>
            </label>
          )}
        </form>
      )}
      {kind === 'vouchers' && (
        <div className="filters">
          <label>
            Namespace voucher{' '}
            <select
              aria-label="Namespace voucher"
              value={provider || 'MOCK'}
              onChange={(event) => {
                setProvider(event.target.value)
                setPage(1)
              }}
            >
              <option value="MOCK">MOCK</option>
              <option value="PRODUCTION">PRODUCTION - record saja</option>
            </select>
          </label>
          <p className="muted">Production tidak diaktifkan; status aktif belum diverifikasi.</p>
        </div>
      )}
      {state.loading ? (
        <Loading />
      ) : state.error ? (
        <ErrorState message={state.error} retry={retry} />
      ) : !state.data?.items.length ? (
        <Empty
          title={`Belum ada ${kind === 'orders' ? 'pesanan' : kind === 'payments' ? 'pembayaran' : 'voucher'} yang sesuai`}
        >
          Coba ubah filter, atau tunggu data tercatat melalui alur backend.
        </Empty>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label={`Tabel ${title}`}>
          <table>
            <thead>
              <tr>
                {(kind === 'orders'
                  ? ['Pesanan', 'Waktu (WIB)', 'Paket', 'Nominal', 'Status', 'Provider', 'Detail']
                  : kind === 'payments'
                  ? ['Transaksi / order', 'Provider', 'Nominal', 'Status', 'Verifikasi', 'Referensi']
                  : ['Voucher', 'Paket / group', 'Mode', 'Provisioning', 'Pengiriman', 'Perangkat']
                ).map((label) => (
                  <th key={label}>{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((item) =>
                kind === 'orders'
                  ? (() => {
                      const row = item as Order
                      return (
                        <tr key={row.id}>
                          <td className="mono">
                            #{shortId(row.id)}
                            <CopyButton text={row.id} label="Salin ID" />
                          </td>
                          <td>{dateTime(row.created_at)}</td>
                          <td>
                            <span className="package-tag">{row.package_code}</span>
                          </td>
                          <td className="amount">{rupiah(row.amount_idr)}</td>
                          <td>
                            <Badge value={row.status} />
                          </td>
                          <td>
                            {row.providers.length ? (
                              row.providers.map((p) => (
                                <Badge
                                  key={p}
                                  value={
                                    p === 'doku_mock'
                                      ? 'MOCK'
                                      : p === 'mayar'
                                      ? 'MAYAR'
                                      : p === 'midtrans_sandbox'
                                      ? 'SANDBOX'
                                      : 'UNKNOWN'
                                  }
                                />
                              ))
                            ) : (
                              <span className="muted">Belum ada</span>
                            )}
                          </td>
                          <td>
                            <button
                              className="detail-button"
                              aria-label={`Detail pesanan ${row.id}`}
                              onClick={() => setSelected(row.id)}
                            >
                              Lihat <ArrowUpRight size={13} />
                            </button>
                          </td>
                        </tr>
                      )
                    })()
                  : kind === 'payments'
                  ? (() => {
                      const row = item as Payment
                      return (
                        <tr key={row.id}>
                          <td>
                            <span className="mono">#{shortId(row.id)}</span>
                            <small>Order #{shortId(row.order_id)}</small>
                          </td>
                          <td>
                            <strong>{row.provider}</strong>
                            <small>
                              <Badge value={row.mode} />
                            </small>
                          </td>
                          <td className="amount">{rupiah(row.amount_idr)}</td>
                          <td>
                            <Badge value={row.status} />
                            <small>{row.raw_status}</small>
                          </td>
                          <td>
                            {row.verified ? (
                              <span className="verified">
                                <CheckCircle2 size={14} /> Terverifikasi
                              </span>
                            ) : (
                              <span className="muted">Belum terverifikasi</span>
                            )}
                            <small>{row.verified_event_count} event tersimpan</small>
                          </td>
                          <td className="reference">
                            {row.reference || '—'}
                            <small>{row.external_transaction_id || 'Belum ada transaction ID'}</small>
                          </td>
                        </tr>
                      )
                    })()
                  : (() => {
                      const row = item as Voucher
                      return (
                        <tr key={row.id}>
                          <td>
                            <strong className="mono">{row.username}</strong>
                            <small>Order #{shortId(row.order_id)}</small>
                          </td>
                          <td>
                            {row.package_code}
                            <small>
                              Group {row.user_group_id} · {row.speed_mbps} Mbps · {row.max_devices} perangkat
                            </small>
                          </td>
                          <td>
                            <Badge value={row.mode} />
                          </td>
                          <td>
                            <Badge value={row.provisioning_status} />
                          </td>
                          <td>
                            <Badge value={row.delivery_status} />
                          </td>
                          <td>
                            <button
                              className="detail-button"
                              disabled={row.mode !== 'MOCK'}
                              onClick={() => setDeviceVoucher(row.id)}
                            >
                              Lihat Perangkat
                            </button>
                          </td>
                        </tr>
                      )
                    })(),
              )}
            </tbody>
          </table>
        </div>
      )}
      {state.data && (
        <div className="pagination">
          <span>
            {state.data.total
              ? `Halaman ${page} dari ${Math.max(1, Math.ceil(state.data.total / state.data.page_size))}`
              : '0 record'}
            {kind === 'vouchers' && ' · MOCK_DELIVERED bukan pesan WhatsApp nyata'}
          </span>
          <div>
            <button aria-label="Halaman sebelumnya" disabled={page === 1} onClick={() => setPage(page - 1)}>
              <ChevronLeft size={16} />
            </button>
            <button
              aria-label="Halaman berikutnya"
              disabled={page * state.data.page_size >= state.data.total}
              onClick={() => setPage(page + 1)}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      )}
      {selected && <OrderDetail id={selected} close={() => setSelected(null)} />}
      {deviceVoucher && <VoucherDevices id={deviceVoucher} close={() => setDeviceVoucher(null)} />}
    </section>
  )
}

function Packages({ refresh, retry }: { refresh: number; retry: () => void }) {
  const [catalogScope, setCatalogScope] = useState<'BOT' | 'LEGACY'>('BOT')
  const state = useResource<Package[]>(`/packages?catalog=${catalogScope}`, refresh)
  if (state.loading) return <Loading />
  if (!state.data) return <ErrorState message={state.error || 'Katalog tidak tersedia.'} retry={retry} />
  return (
    <>
      <div className="info-banner">
        <LockKeyhole size={18} />
        <p>Katalog read-only dari backend ({catalogScope === 'BOT' ? '10 Paket BOT Aktif Resmi' : '8 Arsip Legacy Deprecated/Mock'}). Harga dan profil tidak dapat diubah dari dashboard ini.</p>
      </div>
      <div className="filters" style={{ marginBottom: '12px' }}>
        <button
          type="button"
          className={catalogScope === 'BOT' ? 'primary' : ''}
          onClick={() => setCatalogScope('BOT')}
        >
          Katalog Aktif (10 BOT)
        </button>
        <button
          type="button"
          className={catalogScope === 'LEGACY' ? 'primary' : ''}
          onClick={() => setCatalogScope('LEGACY')}
        >
          Arsip Legacy (8 Non-Aktif)
        </button>
      </div>
      <div className="package-grid">
        {state.data.map((item) => (
          <article className="panel package-card" key={item.code}>
            <span className="eyebrow">{item.display_name || item.code}</span>
            {item.mock_only && <p>MOCK saja · Kuota bersama · Production nonaktif</p>}
            <h2>
              {item.quota_mb / 1024} <span>GB</span>
            </h2>
            <strong className="amount">{rupiah(item.price_idr)}</strong>
            <p>
              {item.duration_minutes < 1440
                ? `${item.duration_minutes / 60} jam`
                : `${item.duration_minutes / 1440} hari`}{' '}
              masa aktif
            </p>
            <dl>
              <div>
                <dt>Ruijie userGroupId</dt>
                <dd>{item.user_group_id ?? 'Belum terverifikasi'}</dd>
              </div>
              <div>
                <dt>authProfileId</dt>
                <dd>{item.auth_profile_id ?? 'Belum terverifikasi'}</dd>
              </div>
              <div>
                <dt>Profil maksimum</dt>
                <dd>{item.speed_mbps} Mbps</dd>
              </div>
              <div>
                <dt>Batas perangkat</dt>
                <dd>{item.max_devices} perangkat</dd>
              </div>
            </dl>
            <span className="readonly-tag">
              <LockKeyhole size={12} />
              Konfigurasi terkunci
            </span>
          </article>
        ))}
      </div>
    </>
  )
}

function SettingsView({ settings }: { settings?: Settings }) {
  if (!settings) return <Loading />
  return (
    <div className="settings-grid">
      <section className="panel settings-card">
        <span className="eyebrow">IDENTITAS LAYANAN</span>
        <h2>Informasi BiConnect</h2>
        <dl>
          <div>
            <dt>WhatsApp resmi</dt>
            <dd>{settings.whatsapp}</dd>
          </div>
          <div>
            <dt>Area layanan</dt>
            <dd>{settings.service_area}</dd>
          </div>
          <div>
            <dt>Akses dashboard</dt>
            <dd>Administrator · read-only</dd>
          </div>
          <div>
            <dt>Lingkungan backend</dt>
            <dd>{settings.environment}</dd>
          </div>
        </dl>
        <p className="muted">
          Nama area menunjukkan cakupan Wi-Fi, bukan pernyataan afiliasi dengan pengelola lokasi.
        </p>
      </section>

      <section className="panel settings-card">
        <span className="eyebrow">LINGKUNGAN DAN INTEGRASI</span>
        <h2>Status konfigurasi</h2>
        {settings.providers.map((p) => (
          <div className="provider-row" key={p.name}>
            <div>
              <strong>{p.name}</strong>
              <small>{p.enabled ? 'Flag lokal aktif' : 'Nonaktif'}</small>
            </div>
            <Badge value={p.mode} />
          </div>
        ))}
        <p className="muted">
          Model target: {settings.gateway.expected_model}. Konfigurasi gateway belum diverifikasi. Tidak ada API key
          atau secret yang dikirim ke dashboard.
        </p>
      </section>
    </div>
  )
}

export default function App() {
  const [loggedIn, setLoggedIn] = useState(false)
  const [active, setActive] = useState<Section>('overview')
  const [open, setOpen] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    const unauthorized = () => {
      clearCredentials()
      setLoggedIn(false)
    }
    const hash = () => {
      const value = window.location.hash.slice(1)
      if (navigation.some((item) => item.id === value)) setActive(value as Section)
      setOpen(false)
    }
    window.addEventListener('admin-unauthorized', unauthorized)
    window.addEventListener('hashchange', hash)
    hash()
    return () => {
      window.removeEventListener('admin-unauthorized', unauthorized)
      window.removeEventListener('hashchange', hash)
    }
  }, [])

  if (!loggedIn) return <Login done={() => setLoggedIn(true)} />
  return (
    <Workspace
      active={active}
      open={open}
      toggle={() => setOpen(!open)}
      refresh={refresh}
      retry={() => setRefresh(refresh + 1)}
      logout={() => {
        clearCredentials()
        setLoggedIn(false)
      }}
    />
  )
}

function Workspace({
  active,
  open,
  toggle,
  refresh,
  retry,
  logout,
}: {
  active: Section
  open: boolean
  toggle: () => void
  refresh: number
  retry: () => void
  logout: () => void
}) {
  const config = useResource<Settings>('/settings', refresh)
  const currentNav = navigation.find((item) => item.id === active)
  const title = currentNav ? currentNav.label : 'Overview'

  // Categorize navigation items
  const categories = ['OPERASIONAL UTAMA', 'JARINGAN & OTOMASI', 'KOMUNIKASI & SIMULASI', 'ANALISIS & SISTEM'] as const

  return (
    <div className="admin-shell">
      <a className="skip-link" href="#main">
        Lewati ke konten
      </a>
      {open && <button className="sidebar-scrim" aria-label="Tutup navigasi" onClick={toggle} />}
      <aside className={`sidebar ${open ? 'is-open' : ''}`}>
        <a href="#overview" className="sidebar-brand">
          <span>
            <Wifi size={22} />
          </span>
          <div>
            BiConnect<small>ADMIN WORKSPACE</small>
          </div>
        </a>

        <nav aria-label="Navigasi dashboard">
          {categories.map((category) => {
            const items = navigation.filter((n) => n.category === category)
            return (
              <div key={category} className="sidebar-section">
                <span className="sidebar-category">{category}</span>
                {items.map((item) => (
                  <a
                    key={item.id}
                    href={'#' + item.id}
                    aria-current={active === item.id ? 'page' : undefined}
                  >
                    <item.icon size={17} />
                    {item.label}
                    {active === item.id && <span className="nav-dot" />}
                  </a>
                ))}
              </div>
            )
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-security">
            <ShieldCheck size={18} />
            <span>
              Akses terlindungi
              <small>Read-only workspace</small>
            </span>
          </div>
          <button onClick={logout}>
            <LogOut size={16} />
            Keluar
          </button>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <div>
            <button
              className="mobile-toggle icon-button"
              aria-label={open ? 'Tutup menu' : 'Buka menu'}
              aria-expanded={open}
              onClick={toggle}
            >
              {open ? <X size={20} /> : <Menu size={20} />}
            </button>
            <span className="breadcrumb">
              Workspace <span>/</span> <strong>{title}</strong>
            </span>
          </div>
          <div className="topbar-right">
            <div className="topbar-indicators">
              <span className="badge badge-stop_sale">
                <Lock size={11} /> STOP_SALE: AKTIF
              </span>
              <Badge value={config.data?.data_mode === 'demo' ? 'DEMO' : 'READ ONLY'} />
            </div>
            <span className="admin-avatar" aria-label="Administrator">
              AD
            </span>
          </div>
        </header>

        <main id="main" tabIndex={-1}>
          <div className="page-title">
            <div>
              <span className="eyebrow">BICONNECT · OPERASIONAL HOTSPOT</span>
              <h1>{active === 'overview' ? 'Overview operasional' : title}</h1>
              <p>
                {active === 'overview'
                  ? 'Pantau aktivitas, dari pesanan hingga kesiapan voucher.'
                  : 'Informasi terpusat, tanpa mengubah data operasional.'}
              </p>
            </div>
            <button className="button secondary" onClick={retry}>
              <RefreshCw size={14} />
              Segarkan
            </button>
          </div>

          {config.data?.data_mode === 'demo' && (
            <div className="demo-banner">DEMO — data uji terisolasi, bukan transaksi nyata.</div>
          )}
          {config.error && <ErrorState message={config.error} retry={retry} />}

          {active === 'overview' ? (
            <Overview refresh={refresh} retry={retry} />
          ) : active === 'real_inventory' ? (
            <RealInventory refresh={refresh} retry={retry} />
          ) : active === 'ops_monitoring' ? (
            <OpsMonitoring refresh={refresh} />
          ) : active === 'network_ai' ? (
            <NetworkAiController refresh={refresh} />
          ) : active === 'packages' ? (
            <Packages refresh={refresh} retry={retry} />
          ) : active === 'settings' ? (
            <SettingsView settings={config.data} />
          ) : active === 'intelligence' ? (
            <NetworkIntelligence refresh={refresh} />
          ) : active === 'communications' ? (
            <Communications refresh={refresh} />
          ) : active === 'whatsapp_simulator' ? (
            <WhatsAppSimulator refresh={refresh} />
          ) : active === 'mac' ? (
            <MacRequests refresh={refresh} />
          ) : active === 'financial_analysis' ? (
            <FinancialAnalysis />
          ) : active === 'operations' ? (
            <Operations refresh={refresh} />
          ) : active === 'ruijie' ? (
            <RuijieReadiness refresh={refresh} retry={retry} />
          ) : (
            <Records key={active} kind={active} refresh={refresh} retry={retry} />
          )}

          {active === 'vouchers' && (
            <>
              <InventoryAudit refresh={refresh} retry={retry} />
              <Outboxes refresh={refresh} retry={retry} />
              <RecoveryReview refresh={refresh} retry={retry} />
            </>
          )}

          <footer className="workspace-footer">
            <span>BiConnect Admin · akses terbatas</span>
            <span>
              <ArrowDownLeft size={12} />
              Data backend · zona waktu WIB
            </span>
          </footer>
        </main>
      </div>
    </div>
  )
}

function Outboxes({ refresh, retry }: { refresh: number; retry: () => void }) {
  return (
    <div className="settings-grid outbox-grid">
      {(['provisioning-jobs', 'deliveries'] as const).map((kind) => (
        <Outbox key={kind} kind={kind} refresh={refresh} retry={retry} />
      ))}
    </div>
  )
}

function Outbox({
  kind,
  refresh,
  retry,
}: {
  kind: 'provisioning-jobs' | 'deliveries'
  refresh: number
  retry: () => void
}) {
  const [page, setPage] = useState(1)
  const state = useResource<Page<{ id: string; order_id?: string; voucher_id?: string; status: string; attempts?: number }>>(
    '/' + kind + '?page=' + page + '&page_size=5',
    refresh,
  )
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>{kind === 'deliveries' ? 'Delivery outbox mock' : 'Provisioning job mock'}</h2>
          <p>Read-only - tidak memicu retry atau pengiriman.</p>
        </div>
        <Badge value="MOCK" />
      </div>
      {state.loading ? (
        <Loading />
      ) : !state.data ? (
        <ErrorState message={state.error || 'Tidak tersedia'} retry={retry} />
      ) : !state.data.items.length ? (
        <Empty />
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Referensi</th>
                <th>Status</th>
                <th>Percobaan</th>
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((row) => (
                <tr key={row.id}>
                  <td className="mono">{shortId(row.order_id || row.voucher_id || row.id)}</td>
                  <td>
                    <Badge value={row.status} />
                  </td>
                  <td>{row.attempts ?? '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="pagination">
        <span>
          Halaman {page} - {state.data?.total ?? 0} record
        </span>
        <div>
          <button aria-label={'Sebelumnya ' + kind} disabled={page === 1} onClick={() => setPage(page - 1)}>
            <ChevronLeft size={16} />
          </button>
          <button
            aria-label={'Berikutnya ' + kind}
            disabled={!state.data || page * 5 >= state.data.total}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
    </section>
  )
}

function RecoveryReview({ refresh, retry }: { refresh: number; retry: () => void }) {
  const [page, setPage] = useState(1)
  const state = useResource<{
    items: {
      id: string
      action: string
      result: string
      voucher_id: string | null
      accounting_preserved: boolean | null
      created_at: string
    }[]
    total: number
    checklist: { items: { name: string; status: string }[] }
    mock_session_count: number
  }>('/voucher-recovery?page=' + page + '&page_size=10', refresh)
  return (
    <section className="panel recovery-review">
      <div className="panel-heading">
        <div>
          <h2>Review pemulihan sesi voucher</h2>
          <p>Rancangan admin read-only. MOCK - tidak mereset kuota atau masa aktif.</p>
        </div>
        <Badge value="MOCK" />
      </div>
      {state.loading ? (
        <Loading />
      ) : !state.data ? (
        <ErrorState message={state.error || 'Data tidak tersedia'} retry={retry} />
      ) : (
        <>
          <div className="recovery-design">
            <p>
              Kick Offline memutus sesi tersangkut. Unbind MAC adalah langkah terpisah. Sesi dengan trafik aktif atau
              ownership tidak pasti memerlukan pemeriksaan admin.
            </p>
            <p>
              {state.data.mock_session_count} telemetri sesi MOCK tersimpan. Status gateway EG310GH-P-E belum diverifikasi.
            </p>
            <ul>
              {state.data.checklist.items.map((item) => (
                <li key={item.name}>
                  {item.name}: <strong>{item.status}</strong>
                </li>
              ))}
            </ul>
            <div className="filters">
              <button className="button secondary" disabled>
                Kick Offline (rancangan)
              </button>
              <button className="button secondary" disabled>
                Unbind MAC (rancangan)
              </button>
            </div>
            <small>
              Persetujuan admin dan operasi production belum diaktifkan. Reset Voucher tidak tersedia sebagai tindakan
              pemulihan.
            </small>
          </div>
          {!state.data.items.length ? (
            <Empty title="Belum ada audit pemulihan sesi" />
          ) : (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Waktu</th>
                    <th>Voucher</th>
                    <th>Tindakan</th>
                    <th>Hasil</th>
                    <th>Akuntansi</th>
                  </tr>
                </thead>
                <tbody>
                  {state.data.items.map((row) => (
                    <tr key={row.id}>
                      <td>{dateTime(row.created_at)}</td>
                      <td className="mono">{row.voucher_id ? shortId(row.voucher_id) : '-'}</td>
                      <td>{row.action}</td>
                      <td>{row.result}</td>
                      <td>
                        {row.accounting_preserved === true
                          ? 'Tetap utuh'
                          : row.accounting_preserved === false
                          ? 'Perlu tinjau'
                          : 'Tidak dinilai'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="pagination">
            <span>
              Halaman {page} - {state.data.total} audit
            </span>
            <div>
              <button
                aria-label="Audit pemulihan sebelumnya"
                disabled={page === 1}
                onClick={() => setPage(page - 1)}
              >
                <ChevronLeft size={16} />
              </button>
              <button
                aria-label="Audit pemulihan berikutnya"
                disabled={page * 10 >= state.data.total}
                onClick={() => setPage(page + 1)}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  )
}

function InventoryAudit({ refresh, retry }: { refresh: number; retry: () => void }) {
  const [page, setPage] = useState(1)
  const [filter, setFilter] = useState('')
  type Stock = {
    package_code: string
    available: number
    allocated: number
    disabled: number
    expired: number
    invalid: number
    mock_created: number
  }
  type Event = {
    id: string
    created_at: string
    package_code: string
    inventory_id: string | null
    order_id: string | null
    job_id: string | null
    action: string
    reason: string
    before_status: string | null
    after_status: string | null
    available_count: number | null
    job_status?: string | null
    delivery_status?: string | null
  }
  const state = useResource<{ items: Stock[]; events: Event[]; total: number; history_note: string }>(
    `/inventory?page=${page}&page_size=20${filter ? '&package=' + encodeURIComponent(filter) : ''}`,
    refresh,
  )
  if (state.loading) return <Loading />
  if (!state.data) return <ErrorState message={state.error || 'Audit inventory tidak tersedia.'} retry={retry} />
  const data = state.data
  return (
    <section className="panel inventory-audit">
      <h2>Inventory voucher MOCK</h2>
      <p>
        {sourceLabel((data as typeof data & { source?: string }).source)}. Read-only. Tidak memuat voucher production
        atau kode rahasia. {data.history_note}
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Paket</th>
              <th>Tersedia</th>
              <th>Dialokasikan</th>
              <th>Kedaluwarsa</th>
              <th>Invalid</th>
              <th>Disabled</th>
              <th>Dibuat MOCK*</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((s) => (
              <tr key={s.package_code}>
                <td>{s.package_code}</td>
                <td className="amount">{s.available}</td>
                <td className="amount">{s.allocated}</td>
                <td className="amount">{s.expired}</td>
                <td className="amount">{s.invalid}</td>
                <td className="amount">{s.disabled}</td>
                <td className="amount">{s.mock_created}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>*Jumlah tercatat sejak ledger tersedia. Kedaluwarsa/invalid dicatat saat allocator memeriksa stok.</p>
      <h3>Ledger pergerakan stok</h3>
      <label>
        Filter paket
        <select
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value)
            setPage(1)
          }}
        >
          <option value="">Semua paket</option>
          {data.items.map((s) => (
            <option key={s.package_code} value={s.package_code}>
              {s.package_code}
            </option>
          ))}
        </select>
      </label>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Waktu</th>
              <th>Paket</th>
              <th>Aksi</th>
              <th>Alasan</th>
              <th>Perubahan</th>
              <th>Stok saat keputusan</th>
              <th>Inventory / order / job</th>
              <th>Provisioning / pengiriman saat ini</th>
            </tr>
          </thead>
          <tbody>
            {data.events.map((e) => (
              <tr key={e.id}>
                <td>{dateTime(e.created_at)}</td>
                <td>{e.package_code}</td>
                <td>{e.action}</td>
                <td>{e.reason}</td>
                <td>
                  {inventoryStatusLabel(e.before_status)} / {inventoryStatusLabel(e.after_status)}
                </td>
                <td className="amount">{e.available_count ?? 'Tidak dicatat'}</td>
                <td className="mono">
                  {e.inventory_id || '-'} / {e.order_id || '-'} / {e.job_id || '-'}
                </td>
                <td>
                  {e.job_status || '-'} / {e.delivery_status || '-'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!data.events.length && <p>Belum ada event inventory pada filter ini.</p>}
      <div className="pagination">
        <span> Halaman {page} </span>
        <div>
          <button className="button secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>
            Sebelumnya
          </button>
          <button
            className="button secondary"
            disabled={page * 20 >= data.total}
            onClick={() => setPage(page + 1)}
          >
            Berikutnya
          </button>
        </div>
      </div>
    </section>
  )
}

function RuijieReadiness({ refresh, retry }: { refresh: number; retry: () => void }) {
  type Readiness = {
    read_only_transport?: {
      requested_mode: string
      live_active: boolean
      permit_issuer_available: boolean
      allowed_host: string
      approval_reference_present: boolean
    }
    read_only_capabilities?: {
      capability: string
      section: string
      method: string
      path: string
      status: string
      note: string
    }[]
    mode: string
    document: { version: string; updated: string }
    configuration: Record<string, boolean>
    flags: Record<string, boolean>
    network: {
      expected_group_id: number
      expected_name: string
      region: string
      tenant_status: string
      live_status: string
    }
    gateway: { expected_model: string; status: string }
    profiles: {
      package_code: string
      user_group_id: number
      auth_profile_id: string | null
      live_status: string
      fixture_status: string
    }[]
    endpoints: {
      section: string
      method: string
      path: string
      documentation_status: string
      implementation_status: string
      note: string
    }[]
    recovery: { status: string; documentation_status: string; note: string }
    fixture_result: { status: string; user_groups: number; remote_vouchers: number; live_evidence: boolean }
    reconciliation: {
      writes: number
      items: { inventory_id: string | null; remote_uuid: string | null; result: string; action: string }[]
    }
    support_questions: string[]
  }
  const state = useResource<Readiness>('/ruijie-readiness', refresh)
  if (state.loading) return <Loading />
  if (!state.data) return <ErrorState message={state.error || 'Kesiapan Ruijie tidak tersedia.'} retry={retry} />
  const d = state.data
  return (
    <section className="panel inventory-audit">
      <h2>Ruijie Integration Readiness</h2>
      <Badge value={d.mode} />
      <p>
        Dokumen {d.document.version}, {d.document.updated}. Fixture sintetis bukan bukti tenant live. VERIFIED_READ_ONLY
        dan VERIFIED_PRODUCTION belum diperoleh.
      </p>
      <h3>Konfigurasi dan batas akses</h3>
      <ul>
        {Object.entries(d.configuration).map(([k, v]) => (
          <li key={k}>
            {k}: <strong>{v ? 'Tersedia secara lokal' : 'Belum dikonfigurasi'}</strong>
          </li>
        ))}
      </ul>
      <ul>
        {Object.entries(d.flags).map(([k, v]) => (
          <li key={k}>
            {k}: <strong>{v ? 'Diminta' : 'Nonaktif'}</strong>
          </li>
        ))}
      </ul>
      <p>
        Network: {d.network.expected_name} / {d.network.expected_group_id}, {d.network.region}. Tenant:{' '}
        {d.network.tenant_status}; network live: {d.network.live_status}. Gateway {d.gateway.expected_model}:{' '}
        {d.gateway.status}.
      </p>
      <h3>Mapping {d.profiles.length} paket</h3>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Paket</th>
              <th>userGroupId</th>
              <th>authProfileId live</th>
              <th>Status live</th>
              <th>Fixture</th>
            </tr>
          </thead>
          <tbody>
            {d.profiles.map((p) => (
              <tr key={p.package_code}>
                <td>{p.package_code}</td>
                <td>{p.user_group_id ?? 'Belum terverifikasi'}</td>
                <td>{p.auth_profile_id ?? 'Belum diperoleh'}</td>
                <td>
                  <Badge value={p.live_status} />
                </td>
                <td>
                  <Badge value={p.fixture_status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Kesiapan transport read-only M3A</h3>
      {d.read_only_transport && (
        <p>
          Mode diminta: {d.read_only_transport.requested_mode}. LIVE aktif:{' '}
          {d.read_only_transport.live_active ? 'Ya' : 'Tidak'}. Otorisasi eksekusi M3A: tidak diterbitkan.
        </p>
      )}
      {d.read_only_capabilities && (
        <ul>
          {d.read_only_capabilities.map((c) => (
            <li key={c.capability}>
              {c.capability}: {c.status} - {c.note}
            </li>
          ))}
        </ul>
      )}
      <h3>Audit endpoint</h3>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Bagian</th>
              <th>Method / path</th>
              <th>Dokumentasi</th>
              <th>Implementasi</th>
              <th>Catatan</th>
            </tr>
          </thead>
          <tbody>
            {d.endpoints.map((e) => (
              <tr key={e.path}>
                <td>{e.section}</td>
                <td className="mono">
                  {e.method} {e.path}
                </td>
                <td>{e.documentation_status}</td>
                <td>{e.implementation_status}</td>
                <td>{e.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Session recovery</h3>
      <p>
        {d.recovery.documentation_status} / {d.recovery.status}: {d.recovery.note}
      </p>
      <h3>Fixture dan rekonsiliasi dry-run</h3>
      <p>
        {d.fixture_result.status}: {d.fixture_result.user_groups} user group, {d.fixture_result.remote_vouchers} voucher
        fixture. Mutasi database: {d.reconciliation.writes}. Inventory MOCK tidak dianggap identitas voucher cloud.
        Maksimum 500 referensi lokal diperiksa; tampil 20 hasil pertama.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Inventory lokal</th>
              <th>UUID fixture</th>
              <th>Hasil</th>
              <th>Aksi</th>
            </tr>
          </thead>
          <tbody>
            {d.reconciliation.items.slice(0, 20).map((r, i) => (
              <tr key={r.inventory_id || r.remote_uuid || i}>
                <td className="mono">{r.inventory_id || '-'}</td>
                <td className="mono">{r.remote_uuid || 'Belum dipetakan'}</td>
                <td>{r.result}</td>
                <td>{r.action}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Perlu konfirmasi Ruijie Support</h3>
      <ul>
        {d.support_questions.map((q) => (
          <li key={q}>{q}</li>
        ))}
      </ul>
    </section>
  )
}

function VoucherDevices({ id, close }: { id: string; close: () => void }) {
  const [revision, setRevision] = useState(0)
  type Snapshot = DeviceSnapshot
  const state = useResource<Snapshot>('/vouchers/' + encodeURIComponent(id) + '/devices', revision)
  const data = state.data
  return (
    <Modal title="Perangkat voucher" eyebrow="VOUCHER HOTSPOT" className="device-modal" close={close}>
      <div className="device-modal-content">
        <div className="device-simulation-note">
          <ShieldCheck size={20} aria-hidden="true" />
          <div>
            <strong>{sourceLabel(data?.source)}</strong>
            <p>
              {data
                ? 'Identitas dan kapasitas dari database lokal; informasi perangkat dari simulasi. Bukan bukti Production.'
                : 'Menunggu kontrak sumber data yang valid. Tidak ada fallback simulasi.'}
            </p>
          </div>
        </div>
        <div className="device-toolbar">
          <span>
            Voucher <strong className="mono">#{shortId(id)}</strong>
          </span>
          <button className="button secondary" disabled={state.loading} onClick={() => setRevision((v) => v + 1)}>
            <RefreshCw size={16} aria-hidden="true" />
            Refresh data perangkat
          </button>
        </div>
        {state.loading ? (
          <Loading />
        ) : !data ? (
          <ErrorState message={state.error || 'Data perangkat tidak tersedia'} retry={() => setRevision((v) => v + 1)} />
        ) : (
          <>
            <h3 className="device-package-name">{data.package_name}</h3>
            <p className="device-association">{associationLabel(data.association_status)}</p>
            <p>
              Sumber identitas: Database lokal. Kelengkapan:{' '}
              {data.collection_status === 'COMPLETE'
                ? 'Lengkap'
                : data.collection_status === 'PARTIAL'
                ? 'Sebagian'
                : 'Belum tersedia'}
              .{' '}
              {data.freshness_status === 'STALE'
                ? 'Data usang (stale)'
                : data.freshness_status === 'FRESH'
                ? 'Data masih segar'
                : 'Kesegaran belum tersedia'}
              .
            </p>
            <p>
              {data.availability === 'AVAILABLE'
                ? 'Data perangkat tersedia (Simulasi)'
                : 'Data perangkat tidak tersedia'}
            </p>
            <dl className="device-metrics" aria-label="Ringkasan perangkat voucher">
              <div>
                <dt>Perangkat online</dt>
                <dd>{data.online_count ?? 'Belum tersedia'}</dd>
                <small>Terhubung dengan relasi voucher</small>
              </div>
              <div>
                <dt>Perangkat terikat</dt>
                <dd>{data.bound_device_count ?? 'Belum tersedia'}</dd>
                <small>Binding pada snapshot simulasi</small>
              </div>
              <div>
                <dt>Kapasitas maksimal voucher</dt>
                <dd>{data.max_device_count ?? 'Belum tersedia'}</dd>
                <small>Batas perangkat yang diizinkan</small>
              </div>
            </dl>
            <dl className="device-facts">
              <div>
                <dt>Kuota total</dt>
                <dd>
                  {data.quota_total_mb === null || data.quota_unit === 'UNKNOWN'
                    ? 'Belum tersedia'
                    : data.quota_total_mb / 1024 + ' GB'}
                </dd>
              </div>
              <div>
                <dt>Kuota digunakan</dt>
                <dd>{data.quota_used_mb === null ? 'Belum tersedia' : data.quota_used_mb + ' MB'}</dd>
              </div>
              <div>
                <dt>Sisa kuota</dt>
                <dd>
                  {data.quota_remaining_mb === null
                    ? 'Belum tersedia / unit belum terverifikasi'
                    : data.quota_remaining_mb + ' MB'}
                </dd>
              </div>
              <div>
                <dt>Masa aktif</dt>
                <dd>
                  {data.duration_minutes === null || data.duration_unit === 'UNKNOWN'
                    ? 'Belum tersedia'
                    : data.duration_minutes + ' menit'}
                </dd>
              </div>
              <div>
                <dt>Aktivasi</dt>
                <dd>{dateTime(data.activated_at)}</dd>
              </div>
              <div>
                <dt>Kedaluwarsa</dt>
                <dd>{dateTime(data.expires_at)}</dd>
              </div>
            </dl>
            <p className="device-network-note">
              Client jaringan: {data.network_client_count ?? 'Belum tersedia'}. Relasi belum terverifikasi:{' '}
              {data.unverified_client_count ?? 'Belum tersedia'}. Client jaringan dan perangkat terikat tidak otomatis
              menjadi perangkat online voucher ini.
            </p>
            <div className="device-cards">
              {data.devices.map((d, i) => (
                <article className="device-snapshot" key={d.client_id || 'device-' + i}>
                  <header>
                    <h3>Perangkat {i + 1}</h3>
                    <span className={'device-status device-status-' + d.status.toLowerCase()}>
                      {deviceStatusLabel(d.status)}
                    </span>
                  </header>
                  <dl className="device-facts">
                    <div>
                      <dt>IP lokal</dt>
                      <dd className="mono">{d.ip ?? 'Tidak tersedia'}</dd>
                    </div>
                    <div>
                      <dt>MAC disamarkan</dt>
                      <dd className="mono">{d.mac ? maskMac(d.mac) : 'Belum tersedia'}</dd>
                    </div>
                    <div>
                      <dt>Terakhir terlihat (WIB)</dt>
                      <dd>{d.last_seen ? dateTime(d.last_seen) : 'Belum tersedia'}</dd>
                    </div>
                    <div>
                      <dt>Client hostname</dt>
                      <dd>{d.hostname ?? 'Tidak disediakan'}</dd>
                    </div>
                    <div>
                      <dt>Gateway / AP</dt>
                      <dd>{d.gateway ?? 'Tidak disediakan'}</dd>
                    </div>
                  </dl>
                </article>
              ))}
            </div>
            {!data.devices.length && <p>Tidak ada perangkat dengan korelasi voucher terverifikasi.</p>}
            <p className="device-update">
              Diambil backend (WIB): {dateTime(data.fetched_at)}. Diamati sumber (WIB):{' '}
              {data.observed_at ? dateTime(data.observed_at) : 'Belum tersedia'}. Refresh manual; tidak ada polling
              otomatis.
            </p>
          </>
        )}
      </div>
    </Modal>
  )
}
