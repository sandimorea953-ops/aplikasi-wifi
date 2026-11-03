import { useState } from 'react'
import { postInteractiveMenu } from '../lib/api'
type Row = { id: string; title: string; description: string }
type View = { mode: 'MOCK'; read_only: true; context_id: string; interactive: { type: 'list'; body: { text: string }; action: { button: string; sections: { rows: Row[] }[] } } }
export function AdminNativeMenu() {
  const [view, setView] = useState<View>(), [result, setResult] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  async function open() {
    setBusy(true); setError('')
    try { const data = await postInteractiveMenu('/interactive/menu', {}) as View; if (data.mode !== 'MOCK' || data.read_only !== true || typeof data.context_id !== 'string' || data.interactive?.type !== 'list' || typeof data.interactive.body?.text !== 'string') throw new Error(); const rows = data.interactive.action.sections.flatMap(s => s.rows); if (!rows.length || rows.length > 10 || rows.some(r => !r.id.startsWith('ad10.' + data.context_id + '.'))) throw new Error(); setView(data) }
    catch { setView(undefined); setError('Menu admin interaktif belum tersedia atau akses ditolak.') }
    finally { setBusy(false) }
  }
  async function choose(row: Row) {
    if (!view) return; setBusy(true); setError('')
    try { const data = await postInteractiveMenu('/interactive/select', { context_id: view.context_id, selection_id: row.id }) as { mode: string; read_only: boolean; live_mutation: boolean; text: string }; if (data.mode !== 'MOCK' || data.read_only !== true || data.live_mutation !== false || typeof data.text !== 'string') throw new Error(); setResult(data.text) }
    catch { setError('Pilihan atau sesi admin ditolak. Buka ulang menu.') }
    finally { setBusy(false) }
  }
  return <section className="panel"><h2>Menu admin interaktif · MOCK</h2><p>Payload list native, akses baca melalui autentikasi server dashboard. Nomor WhatsApp saja tidak memberi akses admin. Tidak ada operasi gateway atau pembayaran nyata.</p><button disabled={busy} onClick={open}>Buka Menu Admin Interaktif</button>{error && <p role="status">{error}</p>}{view && <details open><summary>{view.interactive.action.button}</summary><p>{view.interactive.body.text}</p><div className="quick-actions">{view.interactive.action.sections.flatMap(s => s.rows).map(row => <button key={row.id} disabled={busy} onClick={() => choose(row)}>{row.title}</button>)}</div></details>}{result && <p role="status">{result}</p>}</section>
}
