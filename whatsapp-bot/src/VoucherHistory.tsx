import { useEffect, useRef, useState } from 'react'
import { api, price, requestId, type Session } from './protocol'
import { purchaseDate, statusLabel } from './presentation'
interface Purchase { order_id: string; voucher_id: string | null; created_at: string | null; package_code: string; amount_idr: number; payment_status: string; delivery_status: string; expires_at: null; usage_status: 'UNKNOWN' }
export function VoucherHistory({ session, refreshKey }: { session: Session; refreshKey: string }) {
  const [items, setItems] = useState<Purchase[]>([]), [notice, setNotice] = useState(''), [busy, setBusy] = useState(false)
  const [page, setPage] = useState(1), [total, setTotal] = useState(0), [revision, setRevision] = useState(0), [loading, setLoading] = useState(true), [failed, setFailed] = useState(false)
  const keys = useRef(new Map<string, string>())
  useEffect(() => {
    let active = true; setLoading(true)
    api<{ mode: string; items: Purchase[]; total: number }>(`/sessions/${session.id}/orders?page=${page}`, session).then(r => {
      if (r.mode !== 'MOCK' || !Array.isArray(r.items) || r.items.some(i => i.usage_status !== 'UNKNOWN' || i.expires_at !== null)) throw new Error()
      if (active) { setItems(r.items); setTotal(r.total); setFailed(false) }
    }).catch(() => { if (active) setFailed(true) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [session, refreshKey, page, revision])
  async function act(order: Purchase, action: string) {
    setBusy(true); setNotice('')
    const id = order.order_id + action
    const key = keys.current.get(id) ?? requestId(); keys.current.set(id, key)
    try {
      await api(`/sessions/${session.id}/orders/${order.order_id}/${action}`, session, action === 'cancel' ? {} : { request_key: key })
      setNotice(action === 'cancel' ? 'Pesanan belum dibayar dibatalkan (SIMULASI).' : 'Pengiriman ulang MOCK selesai; voucher yang sama digunakan.')
      setRevision(v => v + 1)
    } catch { setNotice('Permintaan ditolak atau ditunda. Periksa kepemilikan, pembayaran, cooldown, atau hubungi admin. Tidak ada voucher baru dibuat.') }
    finally { setBusy(false) }
  }
  return <section className="panel purchase-history"><h2>Riwayat pembelian voucher</h2><p>Pesanan milik percakapan ini · SIMULASI</p>
    {notice && <p role="status" className="inline-notice">{notice}</p>}
    {loading && <p role="status">Memuat riwayat…</p>}
    {failed ? <p role="alert">Riwayat belum tersedia. <button onClick={() => setRevision(v => v + 1)}>Coba lagi</button></p> : !items.length && !loading ? <p>Belum ada pembelian.</p> : items.map(i => <article key={i.order_id} className="purchase-item"><div className="card-heading"><h3>{i.package_code.replaceAll('_', ' ')}</h3><strong>{price(i.amount_idr)}</strong></div><p className="muted">{purchaseDate(i.created_at)}</p><div className="status-row"><span className="badge">{statusLabel(i.payment_status)}</span><span>{statusLabel(i.delivery_status)}</span></div>
      <details className="order-detail"><summary>Detail</summary><dl><div><dt>Order ID</dt><dd>{i.order_id}</dd></div><div><dt>Pembayaran</dt><dd>{i.payment_status}</dd></div><div><dt>Pengiriman</dt><dd>{i.delivery_status}</dd></div></dl><p>Aktivasi dan kuota diperiksa terpisah di Voucher Saya.</p></details>
      <div className="button-row">{i.payment_status === 'SUCCESS' && i.voucher_id && <button disabled={busy} onClick={() => act(i, 'redeliver')}>Kirim ulang voucher MOCK</button>}{i.payment_status === 'PENDING' && <button disabled={busy} onClick={() => act(i, 'cancel')}>Batalkan order belum dibayar</button>}</div></article>)}
    <div className="pagination"><button disabled={page === 1} onClick={() => setPage(v => v - 1)}>Sebelumnya</button><span>Halaman {page}</span><button disabled={page * 10 >= total} onClick={() => setPage(v => v + 1)}>Berikutnya</button></div>
  </section>
}
