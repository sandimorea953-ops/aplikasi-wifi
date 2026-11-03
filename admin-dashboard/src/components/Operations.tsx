import { useEffect, useState } from 'react'
import { get, postMockAction } from '../lib/api'
import { dateTime, rupiah } from '../lib/format'
import { Badge, Empty, ErrorState, Loading } from './UI'

interface Item { order_id: string; created_at: string; package_code: string; amount_idr: number; payment_status: string; allocation_status: string; delivery_status: string; issues: string[] }
interface Report { mode: 'MOCK'; dry_run: true; items: Item[]; total: number; page: number; page_size: number }
interface AuditEvent { id: string; created_at: string; action: string; actor: string; outcome: string; order_id: string }
export function Operations({ refresh }: { refresh: number }) {
  const [report, setReport] = useState<Report>()
  const [error, setError] = useState('')
  const [page, setPage] = useState(1)
  const [stage, setStage] = useState('')
  const [key, setKey] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const [events, setEvents] = useState<AuditEvent[]>()
  useEffect(() => {
    const controller = new AbortController()
    get<Report>(`/operations?page=${page}&page_size=10${stage ? '&stage=' + stage : ''}`, controller.signal).then(setReport).catch(() => { if (!controller.signal.aborted) setError('Laporan operasional belum tersedia.') })
    get<{ mode: 'MOCK'; items: AuditEvent[] }>('/operations/events', controller.signal).then(r => setEvents(r.items)).catch(() => { if (!controller.signal.aborted) setEvents(undefined) })
    return () => controller.abort()
  }, [refresh, page, stage, revision])
  async function act(id: string, action: string) {
    if (!key || busy) return
    setBusy(true); setError('')
    try {
      await postMockAction(id, action, key)
      setNotice('Aksi MOCK selesai. Tidak ada layanan production yang dihubungi.'); setRevision(v => v + 1)
    } catch { setError('Aksi MOCK ditolak atau gagal. Periksa izin, status, dan audit backend sebelum retry.') }
    finally { setBusy(false) }
  }
  return <section className="panel"><h2>Operasi voucher MOCK</h2><Badge value="MOCK" /><p>Rekonsiliasi dry-run. Angka bukan pendapatan nyata; kuota dan kedaluwarsa tetap UNKNOWN tanpa bukti provider.</p>
    <label>Filter pemenuhan<select value={stage} onChange={e => { setPage(1); setStage(e.target.value) }}><option value="">Semua tahap</option>{['PENDING_PAYMENT', 'PAYMENT_VERIFIED', 'ALLOCATION_FAILED', 'INVENTORY_DEFERRED', 'VOUCHER_ALLOCATED', 'DELIVERY_FAILED', 'MOCK_DELIVERED', 'PAYMENT_CANCELLED', 'PAYMENT_EXPIRED'].map(s => <option key={s}>{s}</option>)}</select></label>
    <details><summary>Aktifkan aksi operator lokal MOCK</summary><p>Akses baca tetap default. Setiap tombol mengonfirmasi aksi simulasi, diperiksa dan diaudit backend. Tidak ada tombol PAID.</p><label>Kapabilitas operator MOCK<input type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)} /></label></details>
    {notice && <p role="status">{notice}</p>}{error && <ErrorState message={error} retry={() => { setError(''); setRevision(v => v + 1) }} />}
    {!report ? <Loading /> : !report.items.length ? <Empty title="Belum ada pembelian voucher">Riwayat akan berasal dari backend.</Empty> : <div className="table-scroll"><table><thead><tr><th>Pesanan / Waktu</th><th>Paket / Harga</th><th>Pembayaran</th><th>Alokasi / Pengiriman</th><th>Temuan / Aksi MOCK</th></tr></thead><tbody>{report.items.map(i => <tr key={i.order_id}><td>{i.order_id}<br />{dateTime(i.created_at)}</td><td>{i.package_code}<br />{rupiah(i.amount_idr)}</td><td>{i.payment_status}</td><td>{i.allocation_status}<br />{i.delivery_status}</td><td>{i.issues.join(', ') || 'Tidak ada temuan pada snapshot'}{key && <div>{[['RETRY_MOCK', 'Konfirmasi retry MOCK'], ['REDELIVER', 'Konfirmasi kirim ulang MOCK'], ['MANUAL_ATTENTION', 'Tandai pemeriksaan admin']].map(([a, label]) => <button className="button secondary" disabled={busy} key={a} onClick={() => act(i.order_id, a)}>{label}</button>)}</div>}</td></tr>)}</tbody></table></div>}
    <div className="pagination"><button disabled={page === 1} onClick={() => setPage(v => v - 1)}>Sebelumnya</button><span>Halaman {page}</span><button disabled={!report || page * 10 >= report.total} onClick={() => setPage(v => v + 1)}>Berikutnya</button></div>
    <h3>Audit operasi terbaru (MOCK)</h3>{events === undefined ? <p>Audit belum tersedia.</p> : events.length === 0 ? <p>Belum ada event operasi.</p> : <ul>{events.map(e => <li key={e.id}>{dateTime(e.created_at)} · {e.action} · {e.outcome} · {e.actor} · {e.order_id}</li>)}</ul>}
  </section>
}
