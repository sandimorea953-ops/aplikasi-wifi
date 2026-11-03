import { useEffect, useRef, useState } from 'react'
import { api, requestId, type Session } from './protocol'

type Entry = { id: string; voucher_id: string; status: string; result: string | null; mode: 'MOCK' }
export default function MacRequests({ session, voucherId }: { session: Session; voucherId: string }) {
  const [items, setItems] = useState<Entry[]>([]), [reason, setReason] = useState('MAC_STILL_BOUND')
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState('')
  const key = useRef(requestId())
  const base = `/sessions/${session.id}`
  useEffect(() => { key.current = requestId(); setNotice('') }, [session.id, voucherId, reason])
  useEffect(() => {
    let alive = true
    api<{ mode: string; items: Entry[] }>(base + '/mac-requests', session)
      .then(data => { if (alive && data.mode === 'MOCK') setItems(data.items) })
      .catch(() => { if (alive) setNotice('Status permohonan belum tersedia. Periksa ulang.') })
    return () => { alive = false }
  }, [base, session])
  async function refresh() {
    const data = await api<{ mode: string; items: Entry[] }>(base + '/mac-requests', session)
    if (data.mode !== 'MOCK') throw new Error('Sumber permohonan tidak sesuai')
    setItems(data.items)
  }
  async function perform(submit: boolean) {
    setBusy(true); setNotice('')
    try {
      if (submit) await api(base + `/vouchers/${voucherId}/mac-requests`, session, { request_key: key.current, reason })
      await refresh(); setNotice(submit ? 'Permohonan MOCK tercatat. Tunggu pemeriksaan admin; MAC belum dilepas.' : 'Status permohonan diperbarui.')
    } catch (e) { setNotice((e as Error).message) } finally { setBusy(false) }
  }
  return <section aria-label="Permohonan MAC simulasi"><h3>MAC masih terikat atau ganti perangkat?</h3><p>Offline belum berarti MAC terlepas. Admin memeriksa kepemilikan dan trafik sebelum tindakan SIMULASI. Kuota dan masa aktif tetap.</p><label>Alasan bantuan<select value={reason} disabled={busy} onChange={e => setReason(e.target.value)}><option value="MAC_STILL_BOUND">Laporkan MAC masih terikat</option><option value="CHANGE_DEVICE">Bantuan penggantian perangkat</option><option value="DEVICE_HELP">Pemeriksaan perangkat saya</option></select></label><button className="secondary" disabled={busy || !voucherId} onClick={() => void perform(true)}>Ajukan pemeriksaan MAC MOCK</button><button className="text-button" disabled={busy} onClick={() => void perform(false)}>Periksa status permohonan</button>{notice && <p role="status">{notice}</p>}<ul>{items.filter(i => i.voucher_id === voucherId).map(i => <li key={i.id}>Permohonan {i.id.slice(0, 8)} · {i.status}{i.result ? ' · ' + i.result : ''}</li>)}</ul><small>Tindakan Ruijie nyata tidak tersedia: MANUAL_ACTION_REQUIRED.</small></section>
}
