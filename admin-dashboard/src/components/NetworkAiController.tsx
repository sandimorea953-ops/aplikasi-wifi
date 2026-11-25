import { useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Cpu,
  Layers,
  Power,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Wifi,
} from 'lucide-react'
import { get, postNetworkAiEmergency, postNetworkAiRollback, postNetworkAiSimulate } from '../lib/api'
import { Badge, ErrorState, Loading } from './UI'
import type {
  NetworkAiCapabilitiesResponse,
  NetworkAiHistoryResponse,
  NetworkAiSimulationResult,
  NetworkAiStateResponse,
} from '../lib/types'

export function NetworkAiController({ refresh }: { refresh: number }) {
  const [stateData, setStateData] = useState<NetworkAiStateResponse | null>(null)
  const [capsData, setCapsData] = useState<NetworkAiCapabilitiesResponse | null>(null)
  const [historyData, setHistoryData] = useState<NetworkAiHistoryResponse | null>(null)
  const [selectedScenario, setSelectedScenario] = useState('STARLINK_RAIN_FADE')
  const [simulationResult, setSimulationResult] = useState<NetworkAiSimulationResult | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')

    Promise.all([
      get<NetworkAiStateResponse>('/network-ai/state', controller.signal),
      get<NetworkAiCapabilitiesResponse>('/network-ai/capabilities', controller.signal),
      get<NetworkAiHistoryResponse>('/network-ai/history', controller.signal),
    ])
      .then(([state, caps, hist]) => {
        setStateData(state)
        setCapsData(caps)
        setHistoryData(hist)
        setLoading(false)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err?.message || 'Gagal memuat status Network AI Controller.')
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [refresh, revision])

  async function handleSimulate() {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await postNetworkAiSimulate(selectedScenario)
      setSimulationResult(res.result as NetworkAiSimulationResult)
      setMessage(`Simulasi skenario '${selectedScenario}' berhasil dijalankan dalam mode DRY_RUN.`)
      setRevision((v) => v + 1)
    } catch {
      setError('Simulasi gagal dijalankan.')
    } finally {
      setBusy(false)
    }
  }

  async function handleToggleEmergency(disable: boolean) {
    setBusy(true)
    setError('')
    try {
      const res = await postNetworkAiEmergency(disable)
      setMessage(res.message)
      setRevision((v) => v + 1)
    } catch {
      setError('Gagal mengubah sakelar darurat.')
    } finally {
      setBusy(false)
    }
  }

  async function handleRollback() {
    setBusy(true)
    setError('')
    try {
      const res = await postNetworkAiRollback()
      setMessage(res.message)
      setRevision((v) => v + 1)
    } catch {
      setError('Rollback kebijakan gagal atau tidak ada snapshot sebelumnya.')
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <Loading />
  if (error && !stateData) {
    return <ErrorState message={error} retry={() => setRevision((v) => v + 1)} />
  }

  const ctrl = stateData?.controller_state
  const telem = stateData?.telemetry_snapshot
  const metrics = telem?.current_metrics
  const analysis = stateData?.congestion_analysis
  const recs = stateData?.recommendations || []
  const freshness = telem?.freshness || 'UNAVAILABLE'

  return (
    <div className="network-ai-container space-y-6">
      {/* Top Banner Notice */}
      <aside className="panel operation-note">
        <div className="flex items-start gap-3">
          <ShieldCheck size={28} className="text-blue-500 shrink-0" />
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-lg font-bold">BiConnect AI Network Controller — Fase 1</h2>
              <Badge value="DRY RUN & SIMULASI SAJA" />
              <Badge value={freshness} />
            </div>
            <p className="text-sm text-gray-600 mt-1">
              Fase 1 beroperasi secara <strong>READ-ONLY & SIMULATION-ONLY</strong>. Pengontrol otonom ke router Ruijie
              ataupun terminal Starlink <strong>TIDAK DIAKTIFKAN</strong> tanpa bukti kapabilitas vendor resmi dan otorisasi tertulis operator.
            </p>
          </div>
        </div>
      </aside>

      {message && <p className="p-3 bg-teal-50 text-teal-800 rounded border border-teal-200" role="status">{message}</p>}
      {error && <p className="p-3 bg-amber-50 text-amber-800 rounded border border-amber-200" role="alert">{error}</p>}

      {/* Network Overview Cards */}
      <section>
        <h3 className="text-md font-semibold text-gray-700 mb-3 flex items-center gap-2">
          <Wifi size={18} /> Telemetri & Kondisi Jaringan
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {/* Active Clients */}
          <article className="metric panel p-4">
            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Klien Terhubung</span>
            <div className="text-2xl font-bold mt-1">
              {metrics?.active_clients !== null && metrics?.active_clients !== undefined
                ? `${metrics.active_clients} Perangkat`
                : <span className="text-amber-600">UNAVAILABLE</span>}
            </div>
            <small className="text-xs text-gray-500">Ruijie Presence Current-User</small>
          </article>

          {/* WAN Downlink */}
          <article className="metric panel p-4">
            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Throughput Downlink</span>
            <div className="text-2xl font-bold mt-1">
              {metrics?.download_mbps !== null && metrics?.download_mbps !== undefined && freshness !== 'UNAVAILABLE'
                ? `${metrics.download_mbps.toFixed(1)} Mbps`
                : <span className="text-amber-600">UNAVAILABLE</span>}
            </div>
            <small className="text-xs text-gray-500">Starlink / Probe WAN In</small>
          </article>

          {/* RTT Latency */}
          <article className="metric panel p-4">
            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Latency (RTT Ping)</span>
            <div className="text-2xl font-bold mt-1">
              {metrics?.latency_ms !== null && metrics?.latency_ms !== undefined && freshness !== 'UNAVAILABLE'
                ? `${metrics.latency_ms.toFixed(1)} ms`
                : <span className="text-amber-600">UNAVAILABLE</span>}
            </div>
            <small className="text-xs text-gray-500">Normal envelope: 35-50ms</small>
          </article>

          {/* Packet Loss */}
          <article className="metric panel p-4">
            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Packet Loss</span>
            <div className="text-2xl font-bold mt-1">
              {metrics?.packet_loss_pct !== null && metrics?.packet_loss_pct !== undefined && freshness !== 'UNAVAILABLE'
                ? `${metrics.packet_loss_pct.toFixed(2)} %`
                : <span className="text-amber-600">UNAVAILABLE</span>}
            </div>
            <small className="text-xs text-gray-500">Threshold aman: &lt; 1.5%</small>
          </article>
        </div>

        {telem?.telemetry_note && (
          <p className="text-xs text-gray-500 mt-2 bg-gray-50 p-2 rounded border border-gray-200">
            <strong>Catatan Telemetri:</strong> {telem.telemetry_note}
            <span className="block mt-1 text-gray-600">
              * Arsitektur Boundary: Terminal Starlink (192.168.100.1) & Router Ruijie berada di LAN fisik lokasi hotspot. VPS Biznet Gio di cloud DC menerima telemetri melalui Local Agent Outbound HTTPS Report via Cloudflare Tunnel.
            </span>
          </p>
        )}
      </section>

      {/* AI Congestion Detection Status */}
      <section className="panel p-5">
        <div className="flex items-center justify-between border-b pb-3 mb-4">
          <div className="flex items-center gap-2">
            <Cpu size={20} className="text-blue-600" />
            <h3 className="font-bold text-gray-800">Analisis Kemacetan Jaringan (AI Congestion Detector)</h3>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">Tingkat Kemacetan:</span>
            <Badge value={analysis?.level || 'UNKNOWN'} />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
          <div>
            <span className="text-xs text-gray-500">Titik Kemacetan Utama (Bottleneck):</span>
            <p className="font-semibold text-gray-800">{analysis?.primary_bottleneck || 'NONE'}</p>
          </div>
          <div>
            <span className="text-xs text-gray-500">Tren Pergerakan (Lightweight Forecast):</span>
            <p className="font-semibold text-gray-800">{analysis?.trend || 'INSUFFICIENT_HISTORY'}</p>
          </div>
          <div>
            <span className="text-xs text-gray-500">Sampel Berkelanjutan (Sustained Window):</span>
            <p className="font-semibold text-gray-800">{analysis?.sustained_samples || 0} sampel</p>
          </div>
        </div>

        <div>
          <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Alasan & Diagnosis Deterministik:</span>
          <ul className="list-disc list-inside mt-1 text-sm text-gray-700 space-y-1">
            {analysis?.reasons && analysis.reasons.length > 0 ? (
              analysis.reasons.map((r, i) => <li key={i}>{r}</li>)
            ) : (
              <li>Kondisi jaringan terpantau stabil.</li>
            )}
          </ul>
        </div>
      </section>

      {/* Recommended QoS Policies & Package Limit Enforcement */}
      <section className="panel p-5">
        <div className="flex items-center justify-between border-b pb-3 mb-3">
          <div className="flex items-center gap-2">
            <Layers size={20} className="text-teal-600" />
            <h3 className="font-bold text-gray-800">Rekomendasi Kebijakan QoS & Kepatuhan Batas Paket</h3>
          </div>
          <span className="text-xs text-gray-500">Batas Ceiling 5.0 Mbps & Ambang Layak Operasional 1.0 Mbps: <strong>AKTIF</strong></span>
        </div>

        <p className="text-sm text-gray-600 mb-3">
          Kontrak paket pelanggan adalah <em>best-effort</em> dengan batas atas 5.0 Mbps (tanpa jaminan minimum CIR).
          Rekomendasi AI tidak pernah melebihi 5.0 Mbps dan mempertahankan ambang operasional 1.0 Mbps untuk memastikan
          DNS dan pesan teks WhatsApp tetap responsif selama kemacetan satelit.
        </p>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Kode Paket</th>
                <th>Batas Atas Paket</th>
                <th>Rekomendasi AI</th>
                <th>Ambang Layak Operasional</th>
                <th>Aksi Kebijakan</th>
                <th>Alasan Penyesuaian</th>
              </tr>
            </thead>
            <tbody>
              {recs.map((rec) => (
                <tr key={rec.recommendation_id}>
                  <td className="font-mono font-medium">{rec.target_package}</td>
                  <td>{(rec.nominal_ceiling_mbps || rec.current_nominal_mbps).toFixed(1)} Mbps</td>
                  <td className="font-bold text-blue-700">{rec.recommended_limit_mbps.toFixed(1)} Mbps</td>
                  <td className="text-teal-700 font-semibold">{(rec.heuristic_min_usable_mbps || rec.guaranteed_floor_mbps).toFixed(1)} Mbps</td>
                  <td><Badge value={rec.action} /></td>
                  <td className="text-xs text-gray-600">{rec.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Safety Controls & Policy Rollback */}
      <section className="panel p-5">
        <div className="flex items-center justify-between border-b pb-3 mb-4">
          <div className="flex items-center gap-2">
            <Power size={20} className="text-amber-600" />
            <h3 className="font-bold text-gray-800">Safety Gates & Status Rollback Kebijakan</h3>
          </div>
          <Badge value={ctrl?.emergency_disabled ? 'SAKELAR DARURAT AKTIF' : 'NORMAL'} />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
          <div>
            <span className="text-xs text-gray-500">Mode Eksekusi:</span>
            <p className="font-bold text-blue-700">{ctrl?.mode || 'DRY_RUN'}</p>
          </div>
          <div>
            <span className="text-xs text-gray-500">Masa Tenang (Cooldown):</span>
            <p className="font-semibold text-gray-800">
              {ctrl?.cooldown_remaining_seconds ? `${ctrl.cooldown_remaining_seconds} detik tersisa` : '0 detik (Siap)'}
            </p>
          </div>
          <div>
            <span className="text-xs text-gray-500">Kesiapan Rollback:</span>
            <p className="font-semibold text-gray-800">
              {ctrl?.rollback_available ? 'Tersedia Snapshot Rollback' : 'Belum Ada Snapshot Riwayat'}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-3">
          {ctrl?.emergency_disabled ? (
            <button
              className="button primary"
              disabled={busy}
              onClick={() => handleToggleEmergency(false)}
            >
              <Power size={16} /> Lepas Sakelar Darurat
            </button>
          ) : (
            <button
              className="button secondary bg-red-50 text-red-700 border-red-300 hover:bg-red-100"
              disabled={busy}
              onClick={() => handleToggleEmergency(true)}
            >
              <AlertTriangle size={16} /> Aktifkan Sakelar Darurat (Freeze)
            </button>
          )}

          <button
            className="button secondary"
            disabled={busy || !ctrl?.rollback_available}
            onClick={handleRollback}
          >
            <RotateCcw size={16} /> Rollback Kebijakan Sebelumnya
          </button>
        </div>
      </section>

      {/* Simulation Runner Interface */}
      <section className="panel p-5">
        <div className="flex items-center justify-between border-b pb-3 mb-3">
          <div className="flex items-center gap-2">
            <Activity size={20} className="text-indigo-600" />
            <h3 className="font-bold text-gray-800">Simulator Skenario Kemacetan (Dry-Run Simulator)</h3>
          </div>
          <Badge value="SIMULASI MATEMATIS" />
        </div>

        <p className="text-sm text-gray-600 mb-4">
          Jalankan uji skenario sintetis untuk mengamati bagaimana AI merespons cuaca buruk tropis Starlink,
          lonjakan beban jam sibuk hotspot, atau handoff satelit tanpa mengubah konfigurasi router fisik sedikit pun.
        </p>

        <div className="flex flex-wrap items-center gap-3 mb-4">
          <label className="text-sm font-medium">Pilih Skenario:</label>
          <select
            value={selectedScenario}
            onChange={(e) => setSelectedScenario(e.target.value)}
            className="border p-2 rounded text-sm min-w-64"
          >
            <option value="STARLINK_RAIN_FADE">Starlink Rain Fade (Hujan Tropis: 35 Mbps, 195ms RTT)</option>
            <option value="PEAK_HOUR_HOTSPOT_SURGE">Peak Hour Hotspot Surge (48 Klien Aktif, 97% WAN)</option>
            <option value="NORMAL_OFF_PEAK">Normal Off-Peak (Cuaca Cerah: 42 Mbps, 38ms RTT)</option>
            <option value="SATELLITE_HANDOVER_BLIP">Satellite Handover Blip (Uji Filter Anti-Flapping)</option>
          </select>

          <button
            className="button primary"
            disabled={busy}
            onClick={handleSimulate}
          >
            <RefreshCw size={15} /> Jalankan Simulasi Dry-Run
          </button>
        </div>

        {simulationResult && (
          <div className="mt-4 p-4 bg-gray-50 border rounded-lg">
            <div className="flex items-center justify-between mb-2">
              <h4 className="font-bold text-sm text-indigo-900">Hasil Simulasi: {simulationResult.scenario_id}</h4>
              <Badge value={simulationResult.mode_tag} />
            </div>
            <p className="text-xs text-gray-700 mb-3">{simulationResult.summary}</p>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-3 bg-white rounded border">
                <strong>Metrik Sebelum Simulasi:</strong>
                <pre className="mt-1 overflow-x-auto text-gray-600">
                  {JSON.stringify(simulationResult.before_metrics, null, 2)}
                </pre>
              </div>
              <div className="p-3 bg-white rounded border">
                <strong>Prediksi Metrik Setelah Penyesuaian:</strong>
                <pre className="mt-1 overflow-x-auto text-gray-600">
                  {JSON.stringify(simulationResult.after_metrics, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Hardware Capability Matrix */}
      <section className="panel p-5">
        <div className="flex items-center justify-between border-b pb-3 mb-3">
          <h3 className="font-bold text-gray-800">Matriks Kapabilitas Perangkat Keras (Faktual vs Asumsi)</h3>
          <span className="text-xs text-gray-500">Audit Arsitektur Jaringan</span>
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Komponen</th>
                <th>Kapabilitas</th>
                <th>Status Audit</th>
                <th>Keterangan Teknis</th>
              </tr>
            </thead>
            <tbody>
              {capsData?.items.map((item, idx) => (
                <tr key={idx}>
                  <td className="font-mono text-xs">{item.component}</td>
                  <td className="font-medium text-xs">{item.capability}</td>
                  <td>
                    <Badge
                      value={
                        item.status === 'DOCUMENTED_UNVERIFIED'
                          ? 'DOC UNVERIFIED'
                          : item.status === 'MOCK_VERIFIED'
                          ? 'MOCK VERIFIED'
                          : item.status === 'BLOCKED_EXTERNAL'
                          ? 'BLOCKED EXT (CODE 5)'
                          : item.status === 'BLOCKED_BY_SAFETY_POLICY'
                          ? 'BLOCKED BY SAFETY'
                          : item.status === 'UNSUPPORTED_BY_VENDOR'
                          ? 'UNSUPPORTED VENDOR'
                          : item.status === 'PENDING_HARDWARE_EVIDENCE'
                          ? 'PENDING HARDWARE'
                          : item.status === 'SIMULATED_ONLY'
                          ? 'SIMULATED ONLY'
                          : item.status === 'VERIFIED_LIVE'
                          ? 'VERIFIED LIVE'
                          : item.status
                      }
                    />
                  </td>
                  <td className="text-xs text-gray-600">{item.details}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Historical Simulation Ledger */}
      {historyData && historyData.simulations.length > 0 && (
        <section className="panel p-5">
          <h3 className="font-bold text-gray-800 mb-3">Riwayat Simulasi & Keputusan Pengontrol</h3>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>ID Simulasi</th>
                  <th>Waktu Eksekusi</th>
                  <th>Skenario</th>
                  <th>Penyesuaian Diajukan</th>
                  <th>Ringkasan</th>
                </tr>
              </thead>
              <tbody>
                {historyData.simulations.slice(-5).reverse().map((sim) => (
                  <tr key={sim.simulation_id}>
                    <td className="font-mono text-xs">{sim.simulation_id}</td>
                    <td className="text-xs">{new Date(sim.executed_at).toLocaleTimeString('id-ID')} WIB</td>
                    <td className="text-xs font-semibold">{sim.scenario_id}</td>
                    <td className="text-xs">{sim.proposed_adjustments?.length || 0} paket</td>
                    <td className="text-xs text-gray-600">{sim.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
