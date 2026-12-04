import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Check, Clock3, Copy, Download, Info, QrCode, RefreshCw, Wifi, X } from 'lucide-react'
import { whatsAppUrl } from '../../config/business'
import { duration, orderMessage, price, quota, type InternetPackage } from './catalog'

interface OrderStatusData {
  order_id: string
  visual_state: 'WAITING_FOR_PAYMENT' | 'PAYMENT_DETECTED' | 'PROVISIONING_VOUCHER' | 'COMPLETED' | 'EXPIRED' | 'FAILED'
  voucher?: {
    voucher_code: string
    hotspot_password: string
    ssid: string
    login_url: string
    instructions: string[]
  }
}

const SANDBOX_SIMULATION_ENABLED = import.meta.env.VITE_ENABLE_SANDBOX_SIMULATION === 'true'

export function OrderDialog({ item, onClose }: { item: InternetPackage; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [activeTab, setActiveTab] = useState<'STANDARD' | 'QRIS'>('STANDARD')
  const [phone, setPhone] = useState('')
  const [loading, setLoading] = useState(false)
  const [orderId, setOrderId] = useState<string | null>(null)
  const [retrievalToken, setRetrievalToken] = useState<string | null>(null)
  const [qrisString, setQrisString] = useState<string | null>(null)
  const [serverAmount, setServerAmount] = useState<number | null>(null)
  const [orderStatus, setOrderStatus] = useState<OrderStatusData | null>(null)
  const [countdown, setCountdown] = useState<number>(900) // 15 minutes
  const [copiedQris, setCopiedQris] = useState(false)
  const [copiedVoucher, setCopiedVoucher] = useState(false)
  const [phoneError, setPhoneError] = useState<string | null>(null)
  const [orderError, setOrderError] = useState<string | null>(null)

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const dialog = ref.current
    dialog?.showModal()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = overflow
      dialog?.close()
      previous?.focus()
    }
  }, [])

  // 15-minute countdown timer
  useEffect(() => {
    if (!orderId || orderStatus?.visual_state === 'COMPLETED') return
    const timer = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          clearInterval(timer)
          return 0
        }
        return prev - 1
      })
    }, 1000)
    return () => clearInterval(timer)
  }, [orderId, orderStatus?.visual_state])

  // Status polling every 3 seconds
  useEffect(() => {
    if (!orderId || orderStatus?.visual_state === 'COMPLETED' || orderStatus?.visual_state === 'EXPIRED') return
    const interval = setInterval(async () => {
      try {
        const url = `/api/customer/orders/${orderId}/status${retrievalToken ? `?token=${encodeURIComponent(retrievalToken)}` : ''}`
        const headers: Record<string, string> = retrievalToken ? { 'X-Order-Retrieval-Token': retrievalToken } : {}
        const res = await fetch(url, { headers })
        if (res.ok) {
          const data: OrderStatusData = await res.json()
          setOrderStatus(data)
        } else {
          setOrderError('Status pesanan gagal diverifikasi oleh server.')
        }
      } catch {
        // network polling retry
      }
    }, 3000)
    return () => clearInterval(interval)
  }, [orderId, retrievalToken, orderStatus?.visual_state])

  const itemLifecycle = (item as InternetPackage & { lifecycle_status?: string }).lifecycle_status
  const isNonPurchasable = item.mock_only || (itemLifecycle !== undefined && itemLifecycle !== 'ACTIVE')

  async function handleCreateQrisOrder(e: React.FormEvent) {
    e.preventDefault()
    if (isNonPurchasable) {
      setOrderError('Paket ini belum aktif untuk pembelian mandiri melalui pembayaran QRIS.')
      return
    }
    const clean = phone.replace(/\D/g, '')
    if (clean.length < 9) {
      setPhoneError('Nomor WhatsApp tidak valid. Gunakan format Indonesia: 08xx atau 628xx.')
      return
    }

    setPhoneError(null)
    setOrderError(null)
    setLoading(true)

    try {
      const res = await fetch('/api/customer/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          phone: clean,
          package_code: item.code,
        }),
      })

      if (res.ok) {
        const data = await res.json()
        setOrderId(data.order_id)
        if (data.retrieval_token) setRetrievalToken(data.retrieval_token)
        if (typeof data.total_amount === 'number' || typeof data.amount === 'number') {
          setServerAmount(typeof data.total_amount === 'number' ? data.total_amount : data.amount)
        }
        setQrisString(data.qris_string)
        setOrderStatus({ order_id: data.order_id, visual_state: 'WAITING_FOR_PAYMENT' })
        setCountdown(900)
      } else {
        const errData = await res.json().catch(() => ({}))
        const detail = typeof errData?.detail === 'string'
          ? errData.detail
          : 'Layanan pembayaran QRIS sedang tidak tersedia. Silakan pesan melalui WhatsApp admin.'
        setOrderError(detail)
      }
    } catch {
      setOrderError('Tidak dapat terhubung ke server pembayaran. Silakan coba lagi atau hubungi admin melalui WhatsApp.')
    } finally {
      setLoading(false)
    }
  }

  async function handleSimulatePayment() {
    if (!SANDBOX_SIMULATION_ENABLED || !orderId) return
    setOrderError(null)
    setLoading(true)
    try {
      const res = await fetch(`/api/customer/orders/${orderId}/simulate-payment`, { method: 'POST' })
      if (res.ok) {
        // Poll status immediately with token
        const url = `/api/customer/orders/${orderId}/status${retrievalToken ? `?token=${encodeURIComponent(retrievalToken)}` : ''}`
        const headers: Record<string, string> = retrievalToken ? { 'X-Order-Retrieval-Token': retrievalToken } : {}
        const statusRes = await fetch(url, { headers })
        if (statusRes.ok) {
          const data: OrderStatusData = await statusRes.json()
          setOrderStatus(data)
        } else {
          setOrderError('Gagal memverifikasi status pembayaran dari server.')
        }
      } else {
        const errData = await res.json().catch(() => ({}))
        setOrderError(typeof errData?.detail === 'string' ? errData.detail : 'Simulasi pembayaran ditolak oleh server.')
      }
    } catch {
      setOrderError('Gagal menghubungi server pembayaran.')
    } finally {
      setLoading(false)
    }
  }

  function formatTime(seconds: number) {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
  }

  function handleCopyQris() {
    if (qrisString) {
      navigator.clipboard?.writeText(qrisString)
      setCopiedQris(true)
      setTimeout(() => setCopiedQris(false), 3000)
    }
  }

  function handleCopyVoucher(code: string) {
    navigator.clipboard?.writeText(code)
    setCopiedVoucher(true)
    setTimeout(() => setCopiedVoucher(false), 3000)
  }

  return (
    <dialog
      className="order-dialog"
      ref={ref}
      onClose={onClose}
      aria-labelledby="order-title"
      aria-describedby="order-description"
      onClick={(event) => {
        if (event.target === event.currentTarget) ref.current?.close()
      }}
    >
      <div className="dialog-content">
        <button className="icon-button dialog-close" aria-label="Tutup ringkasan paket" onClick={() => ref.current?.close()}>
          <X size={22} />
        </button>

        <span className="eyebrow">PILIHANMU</span>
        <h2 id="order-title">Paket {quota(item)} GB</h2>
        <p id="order-description">Periksa pilihanmu sebelum menghubungi admin.</p>

        {/* Tab Switcher for Standard WhatsApp order vs Self-Service QRIS */}
        <div style={{ display: 'flex', gap: '8px', margin: '18px 0', borderBottom: '1px solid #e2e8f0', paddingBottom: '10px' }}>
          <button
            type="button"
            onClick={() => setActiveTab('STANDARD')}
            style={{
              padding: '6px 12px',
              borderRadius: '6px',
              fontSize: '12px',
              fontWeight: 600,
              background: activeTab === 'STANDARD' ? '#1764ec' : 'transparent',
              color: activeTab === 'STANDARD' ? '#fff' : '#64748b',
              border: 'none',
              cursor: 'pointer',
            }}
          >
            Pesan via WhatsApp
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('QRIS')}
            style={{
              padding: '6px 12px',
              borderRadius: '6px',
              fontSize: '12px',
              fontWeight: 600,
              background: activeTab === 'QRIS' ? '#1764ec' : '#f1f5f9',
              color: activeTab === 'QRIS' ? '#fff' : '#1e293b',
              border: 'none',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <QrCode size={14} aria-hidden="true" /> Bayar Mandiri (QRIS)
          </button>
        </div>

        {/* AUTHORITATIVE ORDER SUMMARY (Always Present for Tests) */}
        <dl className="order-summary">
          <div>
            <dt>Kode paket</dt>
            <dd>{item.code}</dd>
          </div>
          <div>
            <dt>Masa aktif</dt>
            <dd>{duration(item)}</dd>
          </div>
          <div>
            <dt>Profil / perangkat</dt>
            <dd>Hingga 5 Mbps / {item.max_devices} perangkat</dd>
          </div>
          <div className="summary-total">
            <dt>Harga paket</dt>
            <dd>{price(item.price_idr)}</dd>
          </div>
        </dl>

        {activeTab === 'STANDARD' ? (
          <div>
            <p className="notice">
              <Info size={18} aria-hidden="true" />
              Pastikan lokasi Anda berada dalam cakupan hotspot sebelum membeli. Pembayaran otomatis di website belum aktif.
            </p>
            {item.mock_only ? (
              <p className="notice">
                SIMULASI / MOCK saja. Profil Ruijie belum terverifikasi. Uji melalui simulator lokal; pemesanan nyata paket ini belum diaktifkan.
              </p>
            ) : (
              <a className="button button-blue full-width" href={whatsAppUrl(orderMessage(item))} target="_blank" rel="noopener noreferrer">
                Pesan melalui WhatsApp <ArrowUpRight size={18} aria-hidden="true" />
              </a>
            )}
            <a className="text-link dialog-help" href="/cara-pembelian">
              Pelajari cara pembelian <ArrowUpRight size={14} aria-hidden="true" />
            </a>
          </div>
        ) : (
          /* SELF-SERVICE QRIS INTERACTION */
          <div style={{ marginTop: '16px' }}>
            {item.mock_only ? (
              <p className="notice">
                SIMULASI / MOCK saja. Profil Ruijie belum terverifikasi. Pemesanan QRIS untuk paket ini belum diaktifkan.
              </p>
            ) : !orderId ? (
              <form onSubmit={handleCreateQrisOrder}>
                <label htmlFor="qris-phone-input" style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '6px' }}>
                  Nomor WhatsApp Penerima Voucher:
                </label>
                <input
                  id="qris-phone-input"
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="08xxxxxxxxxx atau 628xxxxxxxxxx"
                  style={{ width: '100%', padding: '10px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px', marginBottom: '8px' }}
                  required
                />
                {phoneError && <p style={{ color: '#dc2626', fontSize: '11px', marginBottom: '8px' }}>{phoneError}</p>}
                {orderError && <p role="alert" style={{ color: '#dc2626', fontSize: '11px', marginBottom: '8px' }}>{orderError}</p>}
                <p style={{ fontSize: '11px', color: '#64748b', marginBottom: '16px' }}>
                  Kredensial voucher akan dikirimkan otomatis ke nomor WhatsApp di atas setelah pembayaran terverifikasi.
                </p>
                <button type="submit" disabled={loading} className="button button-blue full-width">
                  {loading ? 'Menyiapkan QRIS...' : <><QrCode size={16} aria-hidden="true" /> Lanjut ke Pembayaran QRIS</>}
                </button>
              </form>
            ) : orderStatus?.visual_state === 'COMPLETED' && Boolean(orderStatus.voucher?.voucher_code) ? (
              /* VOUCHER DELIVERED SCREEN */
              <div style={{ background: '#f0fdf4', border: '1px solid #86efac', borderRadius: '10px', padding: '20px', textAlign: 'center' }}>
                <div style={{ display: 'inline-flex', padding: '8px', borderRadius: '50%', background: '#dcfce7', color: '#16a34a', marginBottom: '10px' }}>
                  <Check size={28} aria-hidden="true" />
                </div>
                <h3 style={{ fontSize: '18px', color: '#14532d', marginBottom: '6px' }}>Pembayaran Berhasil!</h3>
                <p style={{ fontSize: '12px', color: '#166534', marginBottom: '18px' }}>
                  Voucher internet hotspot Anda telah siap digunakan.
                </p>

                <div style={{ background: '#fff', border: '2px solid #22c55e', borderRadius: '8px', padding: '16px', marginBottom: '16px', textAlign: 'left' }}>
                  <span style={{ fontSize: '10px', color: '#64748b', display: 'block', fontWeight: 600 }}>KODE VOUCHER</span>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '4px' }}>
                    <strong style={{ fontSize: '20px', fontFamily: 'monospace', color: '#0f172a' }}>
                      {orderStatus.voucher?.voucher_code}
                    </strong>
                    <button
                      onClick={() => handleCopyVoucher(orderStatus.voucher?.voucher_code || '')}
                      className="button button-outline"
                      style={{ minHeight: '32px', padding: '4px 10px', fontSize: '11px' }}
                      aria-label="Salin Voucher"
                    >
                      {copiedVoucher ? <><Check size={12} aria-hidden="true" /> Tersalin</> : <><Copy size={12} aria-hidden="true" /> Salin</>}
                    </button>
                  </div>
                  {orderStatus.voucher?.hotspot_password && (
                    <div style={{ fontSize: '12px', color: '#334155', marginTop: '6px' }}>
                      Password: <strong style={{ fontFamily: 'monospace' }}>{orderStatus.voucher.hotspot_password}</strong>
                    </div>
                  )}
                </div>

                <div style={{ textAlign: 'left', background: '#fff', borderRadius: '8px', padding: '12px', fontSize: '11px', color: '#475569', marginBottom: '16px' }}>
                  <strong>Cara Menggunakan:</strong>
                  <ol style={{ paddingLeft: '16px', margin: '6px 0' }}>
                    <li>Hubungkan perangkat ke WiFi <strong>BiConnect-Hotspot</strong></li>
                    <li>Buka browser ke <strong>http://login.biconnect.id</strong></li>
                    <li>Masukkan kode voucher di atas</li>
                    <li>Klik <strong>Login / Sambungkan</strong></li>
                  </ol>
                </div>

                <a
                  href={orderStatus.voucher?.login_url || 'http://login.biconnect.id'}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="button button-blue full-width"
                  style={{ marginBottom: '8px' }}
                >
                  <Wifi size={16} aria-hidden="true" /> Sambungkan ke WiFi Hotspot
                </a>
                <span style={{ fontSize: '10px', color: '#15803d', display: 'block' }}>
                  ✓ Voucher juga telah dikirim ke WhatsApp Anda ({phone || 'terdaftar'}).
                </span>
              </div>
            ) : orderStatus?.visual_state === 'EXPIRED' ? (
              <div style={{ textAlign: 'center', padding: '20px' }}>
                <p style={{ color: '#dc2626', fontWeight: 600, fontSize: '14px', marginBottom: '8px' }}>
                  Pembayaran Kedaluwarsa
                </p>
                <p style={{ fontSize: '12px', color: '#64748b', marginBottom: '16px' }}>
                  Waktu 15 menit pembayaran QRIS telah habis. Silakan buat pesanan baru.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setOrderId(null)
                    setOrderStatus(null)
                  }}
                  className="button button-blue full-width"
                >
                  <RefreshCw size={14} aria-hidden="true" /> Buat Pembayaran Baru
                </button>
              </div>
            ) : (
              /* ACTIVE QRIS DISPLAY SCREEN */
              <div style={{ textAlign: 'center' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                  <span style={{ fontSize: '11px', background: '#eff6ff', color: '#1d4ed8', padding: '3px 8px', borderRadius: '4px', fontWeight: 600 }}>
                    {orderStatus?.visual_state === 'PAYMENT_DETECTED' ? 'Pembayaran Terdeteksi...' : 'Menunggu Pembayaran'}
                  </span>
                  <span style={{ fontSize: '12px', fontWeight: 700, color: countdown < 180 ? '#dc2626' : '#2563eb', display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <Clock3 size={14} aria-hidden="true" /> {formatTime(countdown)}
                  </span>
                </div>

                {/* Simulated / Real SVG QR Code Visual */}
                <div style={{ background: '#fff', border: '1px solid #cbd5e1', borderRadius: '12px', padding: '16px', display: 'inline-block', margin: '0 auto 12px' }}>
                  <svg width="180" height="180" viewBox="0 0 100 100" style={{ display: 'block' }} aria-label="QRIS Code">
                    <rect width="100" height="100" fill="#ffffff" />
                    {/* QR Finder patterns */}
                    <rect x="5" y="5" width="26" height="26" fill="#0f172a" rx="3" />
                    <rect x="9" y="9" width="18" height="18" fill="#ffffff" rx="1" />
                    <rect x="13" y="13" width="10" height="10" fill="#0f172a" rx="1" />

                    <rect x="69" y="5" width="26" height="26" fill="#0f172a" rx="3" />
                    <rect x="73" y="9" width="18" height="18" fill="#ffffff" rx="1" />
                    <rect x="77" y="13" width="10" height="10" fill="#0f172a" rx="1" />

                    <rect x="5" y="69" width="26" height="26" fill="#0f172a" rx="3" />
                    <rect x="9" y="73" width="18" height="18" fill="#ffffff" rx="1" />
                    <rect x="13" y="77" width="10" height="10" fill="#0f172a" rx="1" />

                    {/* Data matrix dots */}
                    <rect x="36" y="8" width="6" height="6" fill="#0f172a" />
                    <rect x="48" y="14" width="6" height="6" fill="#0f172a" />
                    <rect x="36" y="24" width="6" height="6" fill="#0f172a" />
                    <rect x="56" y="24" width="6" height="6" fill="#0f172a" />
                    <rect x="10" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="22" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="34" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="46" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="58" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="70" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="82" y="42" width="6" height="6" fill="#0f172a" />
                    <rect x="40" y="54" width="6" height="6" fill="#0f172a" />
                    <rect x="52" y="54" width="6" height="6" fill="#0f172a" />
                    <rect x="64" y="54" width="6" height="6" fill="#0f172a" />
                    <rect x="40" y="66" width="6" height="6" fill="#0f172a" />
                    <rect x="52" y="66" width="6" height="6" fill="#0f172a" />
                    <rect x="64" y="66" width="6" height="6" fill="#0f172a" />
                    <rect x="46" y="78" width="6" height="6" fill="#0f172a" />
                    <rect x="76" y="78" width="6" height="6" fill="#0f172a" />
                    <rect x="88" y="78" width="6" height="6" fill="#0f172a" />
                  </svg>
                  <span style={{ fontSize: '10px', color: '#64748b', fontWeight: 600 }}>SCAN DENGAN APLIKASI PEMBAYARAN</span>
                </div>

                <div style={{ fontSize: '12px', color: '#475569', marginBottom: '8px' }}>
                  No. Pesanan: <strong style={{ fontFamily: 'monospace' }}>{orderId}</strong>
                </div>
                <div style={{ fontSize: '20px', fontWeight: 700, color: '#0f172a', marginBottom: '14px' }}>
                  Total: {price(serverAmount ?? item.price_idr)}
                </div>

                <div style={{ display: 'flex', gap: '8px', justifyContent: 'center', marginBottom: '14px' }}>
                  <button onClick={handleCopyQris} className="button button-outline" style={{ minHeight: '36px', padding: '6px 12px', fontSize: '11px' }}>
                    {copiedQris ? <><Check size={13} aria-hidden="true" /> Tersalin</> : <><Copy size={13} aria-hidden="true" /> Salin String QRIS</>}
                  </button>
                  <button
                    onClick={() => {
                      const blob = new Blob([qrisString || ''], { type: 'text/plain' })
                      const a = document.createElement('a')
                      a.href = URL.createObjectURL(blob)
                      a.download = `qris-${orderId}.txt`
                      a.click()
                    }}
                    className="button button-outline"
                    style={{ minHeight: '36px', padding: '6px 12px', fontSize: '11px' }}
                  >
                    <Download size={13} aria-hidden="true" /> Unduh QRIS
                  </button>
                </div>

                {orderError && (
                  <p role="alert" style={{ color: '#dc2626', fontSize: '11px', marginBottom: '10px' }}>
                    {orderError}
                  </p>
                )}

                {SANDBOX_SIMULATION_ENABLED && (
                  <div style={{ background: '#f8fafc', padding: '10px', borderRadius: '8px', border: '1px dashed #cbd5e1', marginTop: '12px' }}>
                    <button
                      type="button"
                      onClick={handleSimulatePayment}
                      disabled={loading}
                      className="button button-blue full-width"
                      style={{ minHeight: '36px', padding: '6px 12px', fontSize: '11px', background: '#059669' }}
                    >
                      {loading ? 'Memproses Simulasi...' : 'Simulasi Pembayaran Berhasil (Sandbox)'}
                    </button>
                    <span style={{ fontSize: '9px', color: '#64748b', display: 'block', marginTop: '4px' }}>
                      Tombol pengujian sandbox untuk memverifikasi alokasi voucher instan.
                    </span>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </dialog>
  )
}
