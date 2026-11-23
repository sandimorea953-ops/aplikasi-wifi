import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock,
  CreditCard,
  MessageSquare,
  Package,
  RefreshCw,
  Send,
  ShieldCheck,
  Smartphone,
  Ticket,
  User,
  Zap,
} from 'lucide-react'
import {
  getSimulatorState,
  postSimulatorMessage,
  postSimulatorPayment,
  postSimulatorReset,
} from '../lib/api'
import { rupiah, shortId } from '../lib/format'
import { Badge, Empty, ErrorState, Loading } from './UI'

interface CustomerPreset {
  phone: string
  name: string
  description: string
  role: string
}

interface PackageItem {
  code: string
  display_name: string
  price_idr: number
  quota_gb: number
  duration_label: string
  speed_mbps: number
  max_devices: number
}

interface OrderInfo {
  order_id: string
  package_code: string
  package_name: string
  price_idr: number
  quota_mb: number
  duration_minutes: number
  max_devices: number
  order_status: string
  payment_status: string
  payment_method: string
  created_at: string
}

interface VoucherInfo {
  voucher_code_raw: string
  voucher_code_masked: string
  hotspot_password: string
  package_code: string
  quota_mb: number
  duration_minutes: number
  max_devices: number
  status: string
}

interface ActionItem {
  id: string
  title: string
  description?: string
  kind: string
}

interface ThreadMessage {
  id: string
  direction: 'inbound' | 'outbound'
  sender: string
  body: string
  phase?: string
  state?: string
  interactive?: {
    has_interactive: boolean
    interactive_type: string
    actions: ActionItem[]
  }
  order_id?: string
  timestamp: number
}

interface SimulatorState {
  customer: {
    phone: string
    phone_masked: string
  }
  router_state: string
  last_selected_package?: string
  current_order?: OrderInfo
  active_voucher?: VoucherInfo
  thread: ThreadMessage[]
  packages: PackageItem[]
  standard_customers: CustomerPreset[]
}

export function WhatsAppSimulator({ refresh }: { refresh: number }) {
  const [phone, setPhone] = useState('62895618314660')
  const [inputPhone, setInputPhone] = useState('62895618314660')
  const [inputText, setInputText] = useState('')
  const [data, setData] = useState<SimulatorState | null>(null)
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [showVoucherCode, setShowVoucherCode] = useState(false)
  const [activeTab, setActiveTab] = useState<'chat' | 'catalog' | 'order'>('chat')
  const threadEndRef = useRef<HTMLDivElement>(null)

  const loadState = async (targetPhone: string) => {
    setLoading(true)
    setError('')
    try {
      const res = await getSimulatorState(targetPhone)
      setData(res)
    } catch (e: any) {
      setError(e.message || 'Gagal memuat simulator state.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadState(phone)
  }, [phone, refresh])

  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [data?.thread])

  const handleSendMessage = async (textToSend: string, selectedId?: string) => {
    if (!textToSend && !selectedId) return
    setSending(true)
    setError('')
    try {
      const res = await postSimulatorMessage(phone, textToSend, selectedId)
      setData(res)
      setInputText('')
    } catch (e: any) {
      setError(e.message || 'Gagal mengirim pesan simulasi.')
    } finally {
      setSending(false)
    }
  }

  const handleSimulatePayment = async () => {
    setSending(true)
    setError('')
    try {
      const res = await postSimulatorPayment(phone, data?.current_order?.order_id, 'QRIS')
      if (res.state) {
        setData(res.state)
      } else {
        await loadState(phone)
      }
    } catch (e: any) {
      setError(e.message || 'Gagal memproses simulasi pelunasan.')
    } finally {
      setSending(false)
    }
  }

  const handleResetSession = async () => {
    if (!confirm('Reset sesi percakapan untuk nomor ini ke Menu Utama?')) return
    setSending(true)
    setError('')
    try {
      const res = await postSimulatorReset(phone)
      setData(res)
    } catch (e: any) {
      setError(e.message || 'Gagal mereset sesi.')
    } finally {
      setSending(false)
    }
  }

  const handlePhoneSwitch = (newPhone: string) => {
    setPhone(newPhone)
    setInputPhone(newPhone)
  }

  const handleCustomPhoneSubmit = (e: FormEvent) => {
    e.preventDefault()
    const clean = inputPhone.replace(/\D/g, '')
    if (clean.length < 8) {
      setError('Nomor telepon minimal 8 digit.')
      return
    }
    const normalized = clean.startsWith('08') ? '628' + clean.slice(2) : clean
    setPhone(normalized)
    setInputPhone(normalized)
  }

  return (
    <section className="panel whatsapp-simulator">
      {/* HEADER & SAFETY BANNER */}
      <div className="panel-heading">
        <div>
          <h2>WhatsApp Commerce Engine & Local Simulator</h2>
          <p>
            Lingkungan simulasi end-to-end terisolasi. Menggunakan <code>CustomerSessionRouter</code> dan
            katalog 10 paket resmi BOT. Tidak ada SMS/pesan WhatsApp riil atau penulisan voucher ke Ruijie Cloud.
          </p>
        </div>
        <div className="simulator-badges">
          <Badge value="MOCK TRANSPORT" />
          <Badge value="STOP_SALE ACTIVE" />
        </div>
      </div>

      {/* TOP CONTROLS: CUSTOMER SELECTOR & SESSION RESET */}
      <div className="simulator-controls-bar">
        <div className="customer-selector">
          <label htmlFor="customer-preset-select">
            <User size={16} />
            <span>Pilih Pelanggan Uji:</span>
          </label>
          <select
            id="customer-preset-select"
            value={phone}
            onChange={(e) => handlePhoneSwitch(e.target.value)}
            disabled={sending}
          >
            {data?.standard_customers?.map((c) => (
              <option key={c.phone} value={c.phone}>
                {c.name} ({c.phone}) — {c.description}
              </option>
            ))}
          </select>
        </div>

        <form className="custom-phone-form" onSubmit={handleCustomPhoneSubmit}>
          <Smartphone size={16} />
          <input
            type="text"
            placeholder="Nomor Kustom (628...)"
            value={inputPhone}
            onChange={(e) => setInputPhone(e.target.value)}
            maxLength={18}
          />
          <button type="submit" className="button secondary" disabled={sending}>
            Ganti
          </button>
        </form>

        <div className="session-status-pill">
          <span>FSM State:</span>
          <strong className="mono">{data?.router_state || 'MENU'}</strong>
        </div>

        <button
          className="button secondary reset-btn"
          onClick={handleResetSession}
          disabled={sending || loading}
          title="Reset Sesi Percakapan"
        >
          <RefreshCw size={15} />
          Reset Sesi
        </button>
      </div>

      {error && <ErrorState message={error} retry={() => loadState(phone)} />}

      {/* MAIN SIMULATOR WORKSPACE */}
      <div className="simulator-grid">
        {/* LEFT / CENTER: INTERACTIVE CHAT WINDOW */}
        <div className="chat-window-container">
          <div className="chat-window-header">
            <div className="bot-identity">
              <span className="bot-avatar">
                <Bot size={20} />
              </span>
              <div>
                <strong>BiConnect Hotspot Official</strong>
                <small className="online-indicator">● Siap Melayani (Simulator Mode)</small>
              </div>
            </div>
            <div className="chat-header-actions">
              <span className="phone-badge">{data?.customer?.phone_masked}</span>
            </div>
          </div>

          <div className="chat-bubbles-scroll" tabIndex={0} aria-label="Percakapan WhatsApp">
            {loading && !data ? (
              <Loading />
            ) : !data?.thread?.length ? (
              <Empty title="Belum ada pesan">
                Pilih paket atau kirim pesan "halo" untuk memulai simulasi.
              </Empty>
            ) : (
              data.thread.map((msg) => (
                <div
                  key={msg.id}
                  className={`chat-bubble-row ${msg.direction === 'inbound' ? 'row-inbound' : 'row-outbound'}`}
                >
                  <div className={`chat-bubble ${msg.direction}`}>
                    <div className="bubble-sender">
                      {msg.direction === 'inbound' ? <User size={13} /> : <Bot size={13} />}
                      <span>{msg.sender}</span>
                      {msg.phase && <span className="bubble-phase-tag">{msg.phase}</span>}
                    </div>

                    <div className="bubble-text">{msg.body}</div>

                    {/* INTERACTIVE ACTIONS RENDERING */}
                    {msg.interactive?.has_interactive && msg.interactive.actions.length > 0 && (
                      <div className="bubble-interactive-actions">
                        <div className="interactive-title">
                          <MessageSquare size={14} />
                          <span>Pilihan Interaktif WhatsApp:</span>
                        </div>
                        <div className="interactive-buttons-list">
                          {msg.interactive.actions.map((act) => (
                            <button
                              key={act.id}
                              className="interactive-action-btn"
                              disabled={sending}
                              onClick={() => handleSendMessage('', act.id)}
                            >
                              <span className="action-title">{act.title}</span>
                              {act.description && <span className="action-desc">{act.description}</span>}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="bubble-time">
                      <Clock size={11} />
                      <span>{new Date(msg.timestamp * 1000).toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' })}</span>
                      {msg.direction === 'outbound' && <CheckCircle2 size={11} className="check-double" />}
                    </div>
                  </div>
                </div>
              ))
            )}
            <div ref={threadEndRef} />
          </div>

          {/* CHAT INPUT BAR */}
          <form
            className="chat-input-bar"
            onSubmit={(e) => {
              e.preventDefault()
              handleSendMessage(inputText)
            }}
          >
            <input
              type="text"
              placeholder="Ketik pesan teks (contoh: menu, 1, katalog, bantuan, halo)..."
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              disabled={sending}
              maxLength={256}
            />
            <button type="submit" className="button primary send-btn" disabled={sending || !inputText.trim()}>
              <Send size={16} />
              <span>Kirim</span>
            </button>
          </form>

          {/* QUICK CHIPS */}
          <div className="quick-action-chips">
            <span className="chip-label">Shortcut:</span>
            {[
              { label: 'Menu', val: 'menu' },
              { label: 'Katalog', val: 'katalog' },
              { label: 'Cek Kuota', id: 'menu_quota' },
              { label: 'Kelola Perangkat', id: 'menu_devices' },
              { label: 'Riwayat', id: 'menu_history' },
              { label: 'Beli Lagi', id: 'menu_repurchase' },
              { label: 'Bantuan', id: 'menu_support' },
            ].map((chip) => (
              <button
                key={chip.label}
                type="button"
                className="chip-btn"
                disabled={sending}
                onClick={() =>
                  chip.id ? handleSendMessage('', chip.id) : handleSendMessage(chip.val || '')
                }
              >
                {chip.label}
              </button>
            ))}
          </div>
        </div>

        {/* RIGHT: OPERATIONAL CONTEXT, ORDER STATUS & VOUCHER VIEWER */}
        <div className="simulator-side-panel">
          {/* TABS HEADER */}
          <div className="side-tabs-header">
            <button
              className={`side-tab-btn ${activeTab === 'chat' ? 'active' : ''}`}
              onClick={() => setActiveTab('chat')}
            >
              <CreditCard size={15} />
              Pesanan & Voucher
            </button>
            <button
              className={`side-tab-btn ${activeTab === 'catalog' ? 'active' : ''}`}
              onClick={() => setActiveTab('catalog')}
            >
              <Package size={15} />
              Katalog 10 Paket
            </button>
          </div>

          {activeTab === 'chat' && (
            <div className="side-tab-content">
              {/* ACTIVE ORDER CARD */}
              <div className="side-card order-card">
                <div className="side-card-header">
                  <CreditCard size={17} />
                  <h3>Pesanan Saat Ini (Order Snapshot)</h3>
                </div>

                {data?.current_order ? (
                  <div className="order-details">
                    <dl className="order-specs-grid">
                      <div>
                        <dt>Order ID</dt>
                        <dd className="mono">#{shortId(data.current_order.order_id)}</dd>
                      </div>
                      <div>
                        <dt>Paket</dt>
                        <dd>
                          <strong>{data.current_order.package_code}</strong>
                        </dd>
                      </div>
                      <div>
                        <dt>Nominal</dt>
                        <dd className="amount">{rupiah(data.current_order.price_idr)}</dd>
                      </div>
                      <div>
                        <dt>Status Pesanan</dt>
                        <dd>
                          <Badge value={data.current_order.order_status} />
                        </dd>
                      </div>
                      <div>
                        <dt>Status Bayar</dt>
                        <dd>
                          <Badge value={data.current_order.payment_status} />
                        </dd>
                      </div>
                      <div>
                        <dt>Batas HP</dt>
                        <dd>{data.current_order.max_devices} Perangkat</dd>
                      </div>
                    </dl>

                    {/* MOCK PAYMENT TRIGGER BUTTON */}
                    {data.current_order.order_status === 'WAITING_PAYMENT' ||
                    data.current_order.order_status === 'DRAFT' ||
                    data.current_order.payment_status === 'UNPAID' ? (
                      <div className="payment-simulation-action">
                        <div className="sim-pay-notice">
                          <Zap size={15} />
                          <span>Simulasikan callback pembayaran sukses dari DOKU:</span>
                        </div>
                        <button
                          className="button primary pay-sim-btn"
                          disabled={sending}
                          onClick={handleSimulatePayment}
                        >
                          <CheckCircle2 size={16} />
                          Simulasi Lunas (Mock Payment)
                        </button>
                      </div>
                    ) : (
                      <div className="order-paid-banner">
                        <CheckCircle2 size={16} />
                        <span>Pesanan telah terverifikasi lunas.</span>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="muted empty-note">Belum ada pesanan aktif untuk nomor ini.</p>
                )}
              </div>

              {/* ACTIVE VOUCHER CARD */}
              <div className="side-card voucher-card">
                <div className="side-card-header">
                  <Ticket size={17} />
                  <h3>Voucher Aktif Terverifikasi</h3>
                </div>

                {data?.active_voucher ? (
                  <div className="voucher-details">
                    <div className="voucher-code-box">
                      <span className="code-label">KODE VOUCHER:</span>
                      <strong className="code-value mono">
                        {showVoucherCode
                          ? data.active_voucher.voucher_code_raw
                          : data.active_voucher.voucher_code_masked}
                      </strong>
                      <button
                        className="toggle-mask-btn"
                        onClick={() => setShowVoucherCode(!showVoucherCode)}
                      >
                        {showVoucherCode ? 'Sembunyikan' : 'Lihat Raw'}
                      </button>
                    </div>

                    <dl className="voucher-specs-grid">
                      <div>
                        <dt>Password Hotspot</dt>
                        <dd className="mono">{data.active_voucher.hotspot_password}</dd>
                      </div>
                      <div>
                        <dt>Paket</dt>
                        <dd>{data.active_voucher.package_code}</dd>
                      </div>
                      <div>
                        <dt>Kapasitas Kuota</dt>
                        <dd>{data.active_voucher.quota_mb / 1024} GB</dd>
                      </div>
                      <div>
                        <dt>Durasi Masa Aktif</dt>
                        <dd>
                          {data.active_voucher.duration_minutes >= 1440
                            ? `${data.active_voucher.duration_minutes / 1440} Hari`
                            : `${data.active_voucher.duration_minutes / 60} Jam`}
                        </dd>
                      </div>
                      <div>
                        <dt>Maksimal HP</dt>
                        <dd>{data.active_voucher.max_devices} Perangkat</dd>
                      </div>
                      <div>
                        <dt>Status Voucher</dt>
                        <dd>
                          <Badge value={data.active_voucher.status || 'ACTIVE'} />
                        </dd>
                      </div>
                    </dl>

                    <div className="voucher-security-note">
                      <ShieldCheck size={14} />
                      <small>Voucher diterbitkan via CustomerSessionRouter simulator.</small>
                    </div>
                  </div>
                ) : (
                  <p className="muted empty-note">Pelanggan ini belum memiliki voucher aktif.</p>
                )}
              </div>
            </div>
          )}

          {activeTab === 'catalog' && (
            <div className="side-tab-content catalog-tab-content">
              <div className="catalog-heading">
                <h4>Pilih Paket Langsung (10 Paket BOT)</h4>
                <p>Klik tombol untuk mengirimkan pilihan paket ke bot simulator:</p>
              </div>
              <div className="catalog-quick-list">
                {data?.packages?.map((pkg) => (
                  <div key={pkg.code} className="catalog-quick-item">
                    <div className="pkg-info">
                      <strong>{pkg.display_name}</strong>
                      <div className="pkg-meta">
                        <span>{pkg.quota_gb} GB</span> · <span>{pkg.duration_label}</span> ·{' '}
                        <span>{pkg.max_devices} HP</span>
                      </div>
                      <span className="pkg-price">{rupiah(pkg.price_idr)}</span>
                    </div>
                    <button
                      className="button secondary select-pkg-btn"
                      disabled={sending}
                      onClick={() => handleSendMessage('', `pkg_${pkg.code.toLowerCase()}`)}
                    >
                      Pilih
                      <ArrowRight size={13} />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
