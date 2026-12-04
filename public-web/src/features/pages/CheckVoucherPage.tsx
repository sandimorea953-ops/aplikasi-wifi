import { useState } from 'react'
import { Check, Copy, ExternalLink, Key, Lock, Phone, Search, ShieldCheck } from 'lucide-react'
import { PageHeading } from './InfoPages'

interface VoucherItem {
  voucher_code: string
  voucher_code_masked: string
  hotspot_password?: string | null
  package_code: string
  package_name: string
  quota_gb: number
  duration_days: number
  max_devices: number
  status: string
  ssid: string
  login_url: string
  credentials_protected?: boolean
}

interface PurchaseItem {
  order_id: string
  created_at: string
  package_code: string
  package_name: string
  amount: number
  status: string
  payment_status: string
}

export function CheckVoucherPage() {
  const [phone, setPhone] = useState('')
  const [retrievalToken, setRetrievalToken] = useState('')
  const [loading, setLoading] = useState(false)
  const [searched, setSearched] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [securityNotice, setSecurityNotice] = useState<string | null>(null)
  const [copiedCode, setCopiedCode] = useState<string | null>(null)
  const [activeVouchers, setActiveVouchers] = useState<VoucherItem[]>([])
  const [history, setHistory] = useState<PurchaseItem[]>([])
  const [phoneMasked, setPhoneMasked] = useState<string>('')
  const [isAuthorized, setIsAuthorized] = useState(false)

  function handleCopy(code: string) {
    navigator.clipboard?.writeText(code)
    setCopiedCode(code)
    setTimeout(() => setCopiedCode(null), 3000)
  }

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault()
    const clean = phone.replace(/\D/g, '')
    const token = retrievalToken.trim()

    if (!clean && !token) {
      setError('Masukkan nomor WhatsApp atau Token Pengambilan pesanan Anda.')
      return
    }

    setLoading(true)
    setError(null)
    setSecurityNotice(null)
    setSearched(true)

    try {
      const payload: Record<string, string> = {}
      if (clean) payload.phone = clean
      if (token) payload.retrieval_token = token

      const res = await fetch('/api/customer/vouchers/lookup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })

      if (res.ok) {
        const data = await res.json()
        if (data.authorized && data.voucher) {
          setIsAuthorized(true)
          setActiveVouchers([data.voucher])
          setHistory([])
          setPhoneMasked(data.customer_phone_masked || clean)
        } else {
          setIsAuthorized(false)
          setActiveVouchers(data.active_vouchers || [])
          setHistory(data.purchase_history || [])
          setPhoneMasked(data.customer_phone_masked || clean)
          if (data.security_notice) {
            setSecurityNotice(data.security_notice)
          }
        }
      } else {
        const errData = await res.json().catch(() => ({}))
        const msg = errData.detail || 'Pencarian voucher gagal. Periksa nomor WhatsApp atau Token Anda.'
        setError(msg)
        setActiveVouchers([])
        setHistory([])
      }
    } catch {
      setError('Gagal terhubung ke server verifikasi voucher. Silakan coba lagi.')
      setActiveVouchers([])
      setHistory([])
      setPhoneMasked('')
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <PageHeading
        label="LAYANAN MANDIRI"
        title="Cek Voucher Saya"
        description="Periksa status voucher internet aktif dan riwayat pembelian hotspot BiConnect Anda secara aman."
      />
      <div className="container narrow" style={{ paddingBottom: '80px' }}>
        <form onSubmit={handleSearch} style={{ background: '#f8fafc', padding: '28px', borderRadius: '12px', border: '1px solid #e2e8f0', marginBottom: '32px' }}>
          <div style={{ display: 'grid', gap: '16px', marginBottom: '16px' }}>
            <div>
              <label htmlFor="phone-input" style={{ display: 'block', fontWeight: 600, fontSize: '14px', marginBottom: '8px', color: 'var(--ink)' }}>
                Nomor WhatsApp Anda
              </label>
              <div style={{ position: 'relative' }}>
                <Phone size={18} style={{ position: 'absolute', left: '14px', top: '50%', transform: 'translateY(-50%)', color: '#94a3b8' }} aria-hidden="true" />
                <input
                  id="phone-input"
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="Contoh: 08123456789 atau 628123456789"
                  style={{ width: '100%', padding: '12px 14px 12px 42px', borderRadius: '8px', border: '1px solid #cbd5e1', fontSize: '14px' }}
                  aria-label="Nomor WhatsApp"
                />
              </div>
            </div>

            <div>
              <label htmlFor="token-input" style={{ display: 'block', fontWeight: 600, fontSize: '14px', marginBottom: '8px', color: 'var(--ink)' }}>
                Token Pengambilan (Opsional — untuk membuka Password Voucher)
              </label>
              <div style={{ position: 'relative' }}>
                <Key size={18} style={{ position: 'absolute', left: '14px', top: '50%', transform: 'translateY(-50%)', color: '#94a3b8' }} aria-hidden="true" />
                <input
                  id="token-input"
                  type="text"
                  value={retrievalToken}
                  onChange={(e) => setRetrievalToken(e.target.value)}
                  placeholder="Token rahasia yang diberikan saat checkout (misal: 32 karakter)"
                  style={{ width: '100%', padding: '12px 14px 12px 42px', borderRadius: '8px', border: '1px solid #cbd5e1', fontSize: '14px', fontFamily: 'monospace' }}
                  aria-label="Token Pengambilan"
                />
              </div>
              <p style={{ fontSize: '12px', color: '#64748b', marginTop: '4px' }}>
                Demi keamanan privasi, password hotspot hanya ditampilkan jika menyertakan Token Pengambilan resmi.
              </p>
            </div>
          </div>

          <button type="submit" disabled={loading} className="button button-blue" style={{ minHeight: '46px', paddingInline: '24px', width: '100%' }}>
            {loading ? 'Memeriksa...' : <><Search size={16} aria-hidden="true" /> Cari Voucher</>}
          </button>

          {error && <p style={{ color: '#dc2626', fontSize: '13px', marginTop: '12px', fontWeight: 500 }}>{error}</p>}
        </form>

        {searched && (
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <span className="eyebrow" style={{ margin: 0 }}>HASIL PENCARIAN: {phoneMasked || 'Pengguna'}</span>
              <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                {isAuthorized ? 'Terotentikasi Penuh' : `${activeVouchers.length} voucher aktif`}
              </span>
            </div>

            {securityNotice && (
              <div style={{ background: '#fef3c7', border: '1px solid #fde047', borderRadius: '8px', padding: '14px', marginBottom: '20px', fontSize: '13px', color: '#854d0e', display: 'flex', gap: '10px', alignItems: 'flex-start' }}>
                <Lock size={18} style={{ flexShrink: 0, marginTop: '2px' }} aria-hidden="true" />
                <div>
                  <strong>Perlindungan Privasi Hotspot:</strong> {securityNotice}
                </div>
              </div>
            )}

            {activeVouchers.length > 0 ? (
              <div style={{ display: 'grid', gap: '16px', marginBottom: '36px' }}>
                {activeVouchers.map((v) => (
                  <article key={v.voucher_code} style={{ background: '#fff', border: '2px solid #3b82f6', borderRadius: '12px', padding: '24px', boxShadow: '0 4px 12px #1d4ed810' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', flexWrap: 'wrap', gap: '8px', marginBottom: '14px' }}>
                      <div>
                        <span style={{ fontSize: '11px', background: '#dbeafe', color: '#1e40af', padding: '3px 8px', borderRadius: '4px', fontWeight: 600 }}>AKTIF</span>
                        <h2 style={{ fontSize: '20px', margin: '6px 0 2px' }}>{v.package_name || v.package_code}</h2>
                        <p style={{ fontSize: '12px', color: 'var(--muted)' }}>{v.quota_gb} GB · {v.duration_days} Hari · Hingga {v.max_devices} Perangkat</p>
                      </div>
                      <a href={v.login_url || 'http://login.biconnect.id'} target="_blank" rel="noopener noreferrer" className="button button-blue" style={{ minHeight: '38px', padding: '8px 14px', fontSize: '12px' }}>
                        Masuk Hotspot <ExternalLink size={14} aria-hidden="true" />
                      </a>
                    </div>

                    <div style={{ background: '#f1f5f9', borderRadius: '8px', padding: '14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
                      <div>
                        <span style={{ fontSize: '11px', color: '#64748b', display: 'block' }}>KODE VOUCHER</span>
                        <strong style={{ fontSize: '20px', letterSpacing: '0.05em', fontFamily: 'monospace', color: '#0f172a' }}>{v.voucher_code}</strong>
                        {v.hotspot_password ? (
                          <div style={{ fontSize: '13px', color: '#15803d', marginTop: '4px', fontWeight: 600 }}>
                            Password: <strong style={{ fontFamily: 'monospace', fontSize: '15px', color: '#0f172a' }}>{v.hotspot_password}</strong>
                          </div>
                        ) : (
                          <div style={{ fontSize: '12px', color: '#b45309', marginTop: '4px', display: 'flex', alignItems: 'center', gap: '4px' }}>
                            <Lock size={12} aria-hidden="true" /> Password dilindungi Token Pengambilan
                          </div>
                        )}
                      </div>
                      <button
                        onClick={() => handleCopy(v.voucher_code)}
                        className="button button-outline"
                        style={{ minHeight: '38px', padding: '8px 14px', fontSize: '12px' }}
                        aria-label="Salin Kode Voucher"
                      >
                        {copiedCode === v.voucher_code ? <><Check size={14} style={{ color: '#16a34a' }} aria-hidden="true" /> Tersalin!</> : <><Copy size={14} aria-hidden="true" /> Salin Kode</>}
                      </button>
                    </div>

                    <p style={{ fontSize: '11px', color: '#64748b', marginTop: '12px' }}>
                      Hubungkan ke WiFi <strong>{v.ssid || 'BiConnect-Hotspot'}</strong> lalu buka {v.login_url || 'http://login.biconnect.id'}.
                    </p>
                  </article>
                ))}
              </div>
            ) : (
              !error && (
                <div style={{ textAlign: 'center', padding: '40px', background: '#f8fafc', borderRadius: '12px', marginBottom: '32px' }}>
                  <ShieldCheck size={36} style={{ color: '#94a3b8', margin: '0 auto 12px' }} aria-hidden="true" />
                  <p style={{ color: '#64748b', fontSize: '14px', margin: 0 }}>Tidak ada voucher aktif untuk nomor atau token ini.</p>
                </div>
              )
            )}

            {history.length > 0 && (
              <div>
                <h3 style={{ fontSize: '16px', marginBottom: '14px', color: 'var(--ink)' }}>Riwayat Pembelian</h3>
                <div style={{ display: 'grid', gap: '8px' }}>
                  {history.map((h) => (
                    <div key={h.order_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '12px 16px', background: '#f8fafc', borderRadius: '8px', fontSize: '13px' }}>
                      <div>
                        <strong style={{ fontFamily: 'monospace', color: '#0f172a' }}>{h.order_id}</strong>
                        <div style={{ color: '#64748b', fontSize: '12px' }}>{h.package_name || h.package_code}</div>
                      </div>
                      <div style={{ textAlign: 'right' }}>
                        <div style={{ fontWeight: 600 }}>Rp {h.amount?.toLocaleString('id-ID')}</div>
                        <span style={{ fontSize: '11px', color: h.status === 'FULFILLED' ? '#16a34a' : '#64748b' }}>{h.status}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </>
  )
}
