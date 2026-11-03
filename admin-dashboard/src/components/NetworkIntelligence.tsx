import { useEffect, useState } from 'react'
import { get, postM7 } from '../lib/api'
import { ErrorState, Loading } from './UI'
interface Device { id_masked: string; kind: string; alias: string; status: string; cpu_percent: number | null; memory_percent: number | null; wan: string; lan: string; poe_available: boolean | null }
interface Report { mode: 'MOCK'; network: { devices: Device[]; online_clients: number | null; freshness_status: string; daily_definition: string; upload_mb?: number | null; download_mb?: number | null }; notifications: { id: string; kind: string; status: string; failure: string | null; attempts: number }[]; audit: { created_at: string; action: string; outcome: string }[] }
const commands = ['RINGKASAN_JARINGAN', 'GATEWAY', 'ACCESS_POINTS', 'SWITCH', 'PENGGUNA_ONLINE', 'TRAFIK', 'TOP_TRAFFIC', 'CPU_RAM', 'WAN_LAN', 'PORT_POE', 'RIWAYAT_GANGGUAN', 'INVENTORY', 'VOUCHER_STATUS', 'PESANAN_BERMASALAH', 'LAPORAN_HARIAN', 'BANTUAN']
export function NetworkIntelligence({ refresh }: { refresh: number }) {
  const [data, setData] = useState<Report>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [page, setPage] = useState(1)
  const [command, setCommand] = useState(commands[0])
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [networkId, setNetworkId] = useState('')
  const [tenant, setTenant] = useState('')
  const [gateway, setGateway] = useState('ONLINE')
  const [ap, setAp] = useState('ONLINE')
  const [sw, setSw] = useState('ONLINE')
  useEffect(() => { const c = new AbortController(); get<Report>('/m7/overview?page=' + page, c.signal).then(setData).catch(() => { if (!c.signal.aborted) setError('Network intelligence MOCK belum tersedia.') }); return () => c.abort() }, [refresh, revision, page])
  async function act(path: string, body: unknown) {
    setBusy(true); setError('')
    try { const result = await postM7(path, body); setMessage(result.message ?? 'Operasi MOCK selesai. Tidak ada panggilan Ruijie LIVE.'); setRevision(v => v + 1) }
    catch { setError('Operasi MOCK ditolak. Periksa autentikasi, scope, cooldown, dan audit backend.') }
    finally { setBusy(false) }
  }
  async function fixture() {
    const observed = new Date().toISOString()
    await act('/network/mock-snapshot', { source: 'MOCK', snapshot_key: 'ui-' + crypto.randomUUID(), tenant_id: tenant.trim() || null, network_id: Number(networkId), observed_at: observed,
      devices: ([['Gateway', gateway], ['AP', ap], ['Switch', sw]] as const).map(([kind, status]) => ({ device_id: 'fixture-' + kind, kind, alias: kind + ' fixture MOCK', status, observed_at: observed })), online_clients: null, flow_unit_verified: false, traffic_period: 'UNKNOWN', collection_status: 'COMPLETE' })
  }
  return <section className="panel"><h2>Network Intelligence MOCK</h2><p>Read-only monitoring dari snapshot fixture; bukan jaringan LIVE. Angka yang tidak terverifikasi tetap UNKNOWN.</p>{error && <ErrorState message={error} retry={() => { setError(''); setRevision(v => v + 1) }} />}{message && <p role="status">{message}</p>}
    <label>Perintah admin<select value={command} onChange={e => setCommand(e.target.value)}>{commands.map(c => <option key={c}>{c}</option>)}</select></label><button className="button secondary" disabled={busy} onClick={() => act('/commands', { command, confirmed: true })}>Jalankan perintah read-only MOCK</button><button className="button secondary" disabled={busy} onClick={() => act('/mock-scheduler/tick', {})}>Proses alert dan pengingat MOCK</button>
    <details><summary>Kontrol snapshot khusus operator MOCK</summary><p>Data sintetis untuk demonstrasi. Isi scope sesuai konfigurasi server. Tidak membuat perangkat atau mengubah gateway. Interval snapshot minimum berlaku.</p><label>ID network scope MOCK<input value={networkId} inputMode="numeric" onChange={e => setNetworkId(e.target.value)} /></label><label>Tenant scope MOCK (kosong jika konfigurasi belum memiliki tenant)<input value={tenant} onChange={e => setTenant(e.target.value)} /></label>{[['Gateway fixture', gateway, setGateway], ['AP fixture', ap, setAp], ['Switch fixture', sw, setSw]].map(([label, value, setter]) => <label key={label as string}>{label as string}<select value={value as string} onChange={e => (setter as (value: string) => void)(e.target.value)}><option>ONLINE</option><option>OFFLINE</option><option>UNKNOWN</option></select></label>)}<button className="button secondary" disabled={busy || !/^\d+$/.test(networkId) || Number(networkId) <= 0} onClick={fixture}>Simpan snapshot sintetis MOCK</button></details>
    {!data ? <Loading /> : <><p>Klien snapshot: {data.network.online_clients ?? 'UNKNOWN'} · {data.network.freshness_status}</p><p>{data.network.daily_definition}</p><p>Trafik kumulatif: upload {data.network.upload_mb ?? 'UNKNOWN'} MB / download {data.network.download_mb ?? 'UNKNOWN'} MB. Bukan bandwidth real-time.</p><div className="table-scroll"><table><thead><tr><th>Perangkat MOCK</th><th>Status</th><th>CPU / RAM</th><th>WAN / LAN / PoE</th></tr></thead><tbody>{data.network.devices.map(d => <tr key={d.id_masked}><td>{d.kind} · {d.alias}<br />{d.id_masked}</td><td>{d.status}</td><td>{d.cpu_percent ?? 'UNKNOWN'} / {d.memory_percent ?? 'UNKNOWN'}</td><td>{d.wan} / {d.lan} / {d.poe_available === null ? 'UNKNOWN' : String(d.poe_available)}</td></tr>)}</tbody></table></div><h3>Antrean notifikasi dan alert MOCK</h3>{data.notifications.length === 0 && <p>Belum ada job.</p>}<ul>{data.notifications.map(n => <li key={n.id}>{n.kind} · {n.status} · attempt {n.attempts} · {n.failure ?? 'Tidak ada failure tercatat'}</li>)}</ul><button disabled={page === 1} onClick={() => setPage(v => v - 1)}>Antrean sebelumnya</button><button disabled={data.notifications.length < 20} onClick={() => setPage(v => v + 1)}>Antrean berikutnya</button><h3>Audit operasional M7</h3><ul>{data.audit.map((a, i) => <li key={i}>{a.created_at} · {a.action} · {a.outcome}</li>)}</ul></>}
  </section>
}
