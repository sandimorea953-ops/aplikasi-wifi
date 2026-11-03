import { useEffect, useRef, useState } from 'react'
import { api, duration, type Package, type Session } from './protocol'
import { progress, quantity, statusLabel } from './presentation'
interface Usage { voucher_id: string; package_code: string; status: string; total_mb: number | null; used_mb: number | null; remaining_mb: number | null; quota_label: string; expires_wib: string; active_devices: number | null; max_devices: number | null; freshness_status: string; activated_at: string | null; expires_at: string | null; lifecycle_verified: boolean }
interface Notification { id: string; message: string; status: string; failure: string | null; actions: { id: string; label: string }[] }
export function SelfService({ session, refreshKey, packages, say, view, onVoucher }: { session: Session; refreshKey: string; packages: Package[]; say: (value: string, focusChat?: boolean) => Promise<void>; view: string; onVoucher: (id: string | null) => void }) {
  const [vouchers, setVouchers] = useState<Usage[]>([]), [jobs, setJobs] = useState<Notification[]>([])
  const [selected, setSelected] = useState(''), [operational, setOperational] = useState(false), [marketing, setMarketing] = useState(false)
  const [notice, setNotice] = useState(''), [failed, setFailed] = useState(false), [loading, setLoading] = useState(true)
  const [noticeView, setNoticeView] = useState(view)
  const [preferencesLoaded, setPreferencesLoaded] = useState(false)
  const consentVersion = useRef(0), consentPending = useRef(false)
  const [revision, setRevision] = useState(0), [busy, setBusy] = useState(false), [page, setPage] = useState(1), [total, setTotal] = useState(0)
  useEffect(() => {
    let active = true; const version = consentVersion.current, pendingAtStart = consentPending.current; setLoading(true)
    Promise.all([api<{ mode: string; items: Usage[]; total: number }>(`/sessions/${session.id}/vouchers?page=${page}`, session), api<{ mode: string; items: Notification[] }>(`/sessions/${session.id}/notifications`, session), api<{ mode: string; operational: boolean; marketing: boolean }>(`/sessions/${session.id}/notification-preferences`, session)]).then(([v, n, p]) => {
      if (v.mode !== 'MOCK' || n.mode !== 'MOCK' || p.mode !== 'MOCK' || !Array.isArray(v.items) || !Array.isArray(n.items)) throw new Error()
      if (active) {
        setVouchers(v.items); setTotal(v.total); setJobs(n.items); setFailed(false)
        // Background chat/usage refreshes must not overwrite a newer consent click.
        if (!pendingAtStart && version === consentVersion.current && !consentPending.current) { setOperational(p.operational); setMarketing(p.marketing); setPreferencesLoaded(true) }
      }
    }).catch(() => { if (active) { setFailed(true); setNotice('Data belum dapat dimuat. Coba periksa kembali.') } }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [session, refreshKey, revision, page])
  const current = vouchers.find(v => v.voucher_id === selected) ?? vouchers[0]
  const id = current?.voucher_id ?? null
  useEffect(() => { onVoucher(id) }, [id, onVoucher])
  async function run(path: string, payload: unknown, rollback?: () => void) {
    const preference = path === '/notification-preferences'
    if (preference) { consentVersion.current += 1; consentPending.current = true }
    setBusy(true); setNotice(''); setNoticeView(view)
    try { await api(`/sessions/${session.id}${path}`, session, payload); setRevision(v => v + 1); setNotice('Perubahan simulasi berhasil disimpan.') }
    catch { rollback?.(); setRevision(v => v + 1); setNotice('Permintaan ditolak atau belum tersedia. Periksa koneksi, kepemilikan, atau hubungi admin.') }
    finally { if (preference) consentPending.current = false; setBusy(false) }
  }
  async function activate(near: boolean) {
    if (!current) return
    const duration = packages.find(p => p.code === current.package_code)?.duration_minutes ?? 0
    const age = near && duration > 1440 ? duration - 1440 : 0
    await run(`/vouchers/${current.voucher_id}/mock-activation`, { activated_at: new Date(Date.now() - age * 60000).toISOString(), event_id: 'm7-' + current.voucher_id.replaceAll('-', '') })
  }
  async function usageFixture() {
    if (!current) return
    setBusy(true); setNotice(''); setNoticeView(view)
    try {
      const value = await api<Usage>(`/sessions/${session.id}/vouchers/${current.voucher_id}/usage`, session)
      if (value.status !== 'IN_USE' || !value.lifecycle_verified || !value.activated_at || !value.expires_at || !progress(value.total_mb, value.used_mb)) throw new Error()
      await api(`/sessions/${session.id}/mock-usage`, session, { source: 'MOCK', voucher_id: value.voucher_id, status: value.status, total_mb: value.total_mb, used_mb: Math.floor(value.total_mb! / 4), units_verified: true, activated_at: value.activated_at, expires_at: value.expires_at, lifecycle_verified: true, current_clients: value.active_devices, max_clients: value.max_devices, observed_at: new Date().toISOString(), evidence: 'OPERATOR_QUOTA_FIXTURE_NOT_LIVE' })
      setRevision(v => v + 1); setNotice('Fixture kuota 25% disimpan; aktivasi dan kedaluwarsa tetap sama.')
    } catch { setNotice('Fixture ditolak. Diperlukan voucher aktif dengan kuota dan masa berlaku terverifikasi.') }
    finally { setBusy(false) }
  }
  async function tick() {
    setBusy(true); setNoticeView(view)
    try { await api('/mock-scheduler/tick', undefined, {}); setRevision(v => v + 1); setNotice('Scheduler MOCK selesai. SENT belum berarti DELIVERED.') }
    catch { setNotice('Scheduler MOCK gagal; periksa konfigurasi lokal.') }
    finally { setBusy(false) }
  }
  const meter = current ? progress(current.total_mb, current.used_mb) : null
  const packageName = (code: string) => { const p = packages.find(p => p.code === code); return p ? p.display_name || `${p.quota_mb / 1024} GB · ${duration(p.duration_minutes)}` : code }
  const picker = (label: string) => <label>{label}<select value={current?.voucher_id ?? ''} disabled={busy} onChange={e => setSelected(e.target.value)}>{vouchers.map(v => <option key={v.voucher_id} value={v.voucher_id}>{packageName(v.package_code)} · #{v.voucher_id.slice(0, 8)}</option>)}</select></label>
  return <>
    <section className="panel voucher-summary" aria-label="Layanan mandiri voucher MOCK" hidden={view !== 'vouchers'}>
      {loading && <p role="status">Memuat voucher…</p>}{failed ? <p role="alert">Data belum tersedia. <button onClick={() => setRevision(v => v + 1)}>Coba lagi</button></p> : !current ? <div className="empty-state"><h2>Belum ada voucher</h2><p>Voucher akan muncul setelah pembayaran dan pengiriman simulasi selesai.</p><button onClick={() => say('paket')}>Beli Voucher</button></div> : <>
      {picker('Pilih voucher Anda')}<article className="voucher-card"><div className="card-heading"><h2>{packageName(current.package_code)}</h2><span className="badge">{statusLabel(current.status)}</span></div>
      {current.status === 'UNUSED' && <p>Voucher belum digunakan.</p>}
      <dl className="metric-grid"><div><dt>Sisa kuota</dt><dd>{current.quota_label === 'Tidak dibatasi' ? 'Tidak dibatasi' : quantity(current.remaining_mb, 'MB')}</dd></div><div><dt>Kuota terpakai</dt><dd>{quantity(current.used_mb, 'MB')}</dd></div><div><dt>Masa berlaku</dt><dd>{current.lifecycle_verified && current.expires_at ? current.expires_wib : 'Belum tersedia'}</dd></div><div><dt>Perangkat aktif</dt><dd>{quantity(current.active_devices)} <small>/ maks. {quantity(current.max_devices)}</small></dd></div></dl>
      {meter && <progress aria-label="Kuota terpakai" value={meter.used} max={meter.total} />}
      <p className="muted">Data simulasi{current.freshness_status === 'STALE' ? ' · perlu diperbarui' : ''}. Bukan pembacaan Ruijie LIVE.</p>
      <button className="secondary" disabled={busy} onClick={async () => { await say('voucher ' + current.voucher_id); await say('cek kuota', false) }}>Cek Kuota melalui chat</button></article></>}
      <div className="pagination"><button disabled={page === 1} onClick={() => setPage(v => v - 1)}>Voucher sebelumnya</button><span>Halaman {page}</span><button disabled={page * 10 >= total} onClick={() => setPage(v => v + 1)}>Voucher berikutnya</button></div>
    </section>
    <section className="panel notification-settings" hidden={view !== 'settings'}><h2>Pengaturan Notifikasi</h2><p>Ubah sesuai pilihan Anda. Kedua persetujuan ini terpisah.</p>
      <label className="preference"><input type="checkbox" checked={operational} disabled={busy || !preferencesLoaded || failed} onChange={e => { setOperational(e.target.checked); void run('/notification-preferences', { operational: e.target.checked, marketing }, () => setOperational(operational)) }} /><span><strong>Pengingat masa berlaku voucher</strong><small>{operational ? 'Aktif' : 'Nonaktif'}</small></span></label>
      <label className="preference"><input type="checkbox" checked={marketing} disabled={busy || !preferencesLoaded || failed} onChange={e => { setMarketing(e.target.checked); void run('/notification-preferences', { operational, marketing: e.target.checked }, () => setMarketing(marketing)) }} /><span><strong>Penawaran pembelian voucher baru</strong><small>{marketing ? 'Aktif' : 'Nonaktif'}</small></span></label><small>Simulasi lokal. Tidak mengirim WhatsApp nyata.</small></section>
    <section className="panel reminders" hidden={view !== 'chat' || jobs.length === 0}><h2>Notifikasi voucher · SIMULASI</h2>{jobs.map(j => <article key={j.id}><p>{j.message}</p><div className="button-row">{j.actions.map(a => <button key={a.id} disabled={busy} onClick={async () => { await say(a.id); setRevision(v => v + 1) }}>{a.label}</button>)}</div></article>)}</section>
    <section className="panel operator-voucher" aria-label="Kontrol voucher MOCK" hidden={view !== 'operator'}><h2>Aktivasi, penggunaan & notifikasi MOCK</h2>{!current ? <p>Belum ada voucher untuk diuji.</p> : <>{picker('Voucher untuk pengujian')}<p>Status fixture: <strong>{current.status}</strong> · sumber MOCK · {current.freshness_status}</p><p>Aktivasi terpisah dari pembayaran; tombol H-1 mensimulasikan waktu aktivasi lampau.</p><div className="button-row"><button disabled={busy || current.status !== 'UNUSED'} onClick={() => activate(false)}>Aktivasi MOCK sekarang</button><button disabled={busy || current.status !== 'UNUSED'} onClick={() => activate(true)}>Aktivasi MOCK mendekati H-1</button><button disabled={busy || current.status !== 'IN_USE' || !meter || !current.lifecycle_verified} onClick={usageFixture}>Simulasikan kuota terpakai 25%</button></div></>}
      <button disabled={busy} onClick={tick}>Jalankan scheduler H-1 MOCK</button>
      {jobs.map(j => <article key={j.id}><p>Status notifikasi: {j.status}{j.failure && ' · ' + j.failure}</p>{j.status === 'SENT' && <button disabled={busy} onClick={() => run(`/notifications/${j.id}/mock-status`, { status: 'delivered' })}>Simulasikan receipt DELIVERED</button>}</article>)}
    </section>
    <section className="panel support" hidden={view !== 'help'}><h2>Bantuan WiFi</h2><p>Pilih kendala Anda. Tindakan sensitif tetap memerlukan bukti kepemilikan.</p><div className="support-grid">{['Voucher tidak bisa digunakan', 'Kode voucher tidak diterima', 'Internet lambat', 'WiFi tidak terhubung', 'Voucher kedaluwarsa', 'Bantuan pembayaran', 'Hubungi admin'].map(t => <button key={t} disabled={busy} onClick={() => say(t)}>{t}</button>)}</div></section>
    {notice && noticeView === view && <p role="status" className="inline-notice">{notice}</p>}
  </>
}
