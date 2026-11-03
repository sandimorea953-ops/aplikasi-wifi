import { useEffect, useRef, useState } from 'react'
import { api, requestId, type Session } from './protocol'

type Row = { id: string; title: string; description?: string }
type Wire = { type: 'list' | 'button'; header?: { text: string }; body: { text: string }; footer?: { text: string }; action: { button?: string; sections?: { title: string; rows: Row[] }[]; buttons?: { type: 'reply'; reply: Row }[] } }
type View = { mode: 'MOCK'; native_live_verified: false; context_id: string; phase: string; interactive: Wire; expires_at: string }
function checked(value: View): View {
  if (value.mode !== 'MOCK' || value.native_live_verified !== false || !/^[a-f0-9]{32}$/.test(value.context_id) || typeof value.interactive?.body?.text !== 'string') throw new Error('Kontrak menu tidak valid.')
  const wire = value.interactive
  if (wire.body.text.length > 1024 || !['list', 'button'].includes(wire.type)) throw new Error('Kontrak menu tidak valid.')
  const rows = wire.type === 'list' ? wire.action.sections?.flatMap(s => s.rows) : wire.action.buttons?.map(b => b.reply)
  if (!rows?.length || rows.length > (wire.type === 'list' ? 10 : 3) || rows.some(r => !r.id.startsWith('m10.' + value.context_id + '.') || typeof r.title !== 'string')) throw new Error('Kontrak pilihan tidak valid.')
  return value
}
export default function InteractiveMenu({ session, refreshKey, changed }: { session: Session; refreshKey: string; changed: () => Promise<void> }) {
  const [view, setView] = useState<View>(), [error, setError] = useState(''), [busy, setBusy] = useState(false), [selected, setSelected] = useState('')
  const pending = useRef<{ context_id: string; selection_id: string; message_id: string } | null>(null)
  useEffect(() => { let active = true; api<View>(`/sessions/${session.id}/interactive/open`, session, {}).then(value => { if (active) { setView(checked(value)); setError('') } }).catch(() => { if (active) { setView(undefined); setError('Menu interaktif belum tersedia. Gunakan perintah teks atau segarkan menu.') } }); return () => { active = false } }, [session, refreshKey])
  async function click(row: Row) {
    if (!view || busy) return
    setBusy(true); setError('')
    if (pending.current?.selection_id !== row.id) pending.current = { context_id: view.context_id, selection_id: row.id, message_id: requestId() }
    try { const result = await api<View>(`/sessions/${session.id}/interactive/select`, session, pending.current); setView(checked(result)); setSelected(row.title); pending.current = null; await changed() }
    catch { setError('Pilihan ditolak atau menu berubah. Segarkan menu; transaksi tidak dikonfirmasi ulang otomatis.') }
    finally { setBusy(false) }
  }
  async function reopen() { setBusy(true); try { setView(checked(await api<View>(`/sessions/${session.id}/interactive/open`, session, {}))); pending.current = null; setError('') } catch { setError('Gunakan perintah teks sementara menu tidak tersedia.') } finally { setBusy(false) } }
  return <section className="panel native-menu" aria-label="Menu WhatsApp interaktif"><div className="card-heading"><h2>Menu WhatsApp interaktif</h2><button className="text-button" disabled={busy} onClick={reopen}>Segarkan menu</button></div><p className="native-disclaimer">SIMULASI · payload native API.CO.ID · LIVE belum diverifikasi</p>{error && <p role="status">{error}</p>}{view && <div className="native-message"><h3>{view.interactive.header?.text || 'BiConnect'}</h3><p className="native-body">{view.interactive.body.text}</p>{view.interactive.type === 'list' ? <details key={view.context_id}><summary>{view.interactive.action.button}</summary>{view.interactive.action.sections?.map(section => <div key={section.title} role="group" aria-label={section.title}>{section.rows.map(row => <button key={row.id} aria-label={'Interaktif: ' + row.title} disabled={busy} onClick={() => click(row)}><strong>{row.title}</strong><small>{row.description}</small></button>)}</div>)}</details> : <div className="native-buttons">{view.interactive.action.buttons?.map(button => <button key={button.reply.id} aria-label={'Interaktif: ' + button.reply.title} disabled={busy} onClick={() => click(button.reply)}>{button.reply.title}</button>)}</div>}<small>{view.interactive.footer?.text}</small></div>}{selected && <p role="status">Dipilih: {selected}</p>}</section>
}
