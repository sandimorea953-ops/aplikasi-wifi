import { useEffect, useState } from 'react'
import { AlertTriangle, CreditCard, FileText, RotateCcw, ShieldCheck } from 'lucide-react'
import { get } from '../lib/api'
import { dateTime, rupiah, shortId } from '../lib/format'
import type { OpsHealthPanelResponse } from '../lib/types'
import { Badge, Empty, ErrorState, Loading } from './UI'

export function OpsMonitoring({ refresh }: { refresh: number }) {
  const [data, setData] = useState<OpsHealthPanelResponse | null>(null)
  const [pilot, setPilot] = useState<{
    emergency_stop_active: boolean
    allowed_sender_masked: string | null
    allowed_recipient_masked: string | null
    max_outbound_messages: number
    consumed_outbound_messages: number
    adapter_health?: { mode?: string }
    payment_sandbox_status?: { doku_mode?: string }
    ruijie_mock_status?: { ruijie_mode?: string }
    trial_authorization?: { historical_m30_4?: { status?: string }; requires_fresh_operator_approval?: boolean }
  } | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    setData(null)
    get<OpsHealthPanelResponse>('/ops-health-panel', controller.signal)
      .then((res) => setData(res))
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err?.message || 'Gagal memuat panel status DOKU, refund, dan audit.')
        }
      })
    get<typeof pilot>('/pilot-console', controller.signal)
      .then((res) => {
        if (res && typeof res.emergency_stop_active === 'boolean') {
          setPilot(res)
        }
      })
      .catch(() => {})
    return () => controller.abort()
  }, [refresh, revision])

  if (error) return <ErrorState message={error} retry={() => setRevision((v) => v + 1)} />
  if (!data) return <Loading />

  const doku = data.doku_status

  return (
    <div className="space-y-6">
      <div className="info-banner">
        <ShieldCheck size={18} />
        <p>
          Panel read-only terautentikasi untuk status gateway pembayaran DOKU, peringatan insiden, antrean outbox notifikasi,
          riwayat refund teraudit, dan log aktivitas operator. Diperbarui {dateTime(data.generated_at)} WIB.
        </p>
      </div>

      {/* DOKU Payment Gateway Status & Notification Outbox */}
      <div className="overview-grid">
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2><CreditCard size={18} style={{ display: 'inline', marginRight: 6 }} />Status Gateway Pembayaran DOKU</h2>
              <p>Konfigurasi aktif & pemisahan Sandbox vs Production</p>
            </div>
            <Badge value={doku.production_enabled ? 'PRODUCTION' : 'SANDBOX'} />
          </div>
          <dl className="detail-grid">
            <div><dt>Mode DOKU aktif</dt><dd className="mono">{doku.mode.toUpperCase()}</dd></div>
            <div><dt>Gerbang Production aktif</dt><dd>{doku.production_enabled ? 'Ya' : 'Tidak (Terkunci aman)'}</dd></div>
            <div><dt>DOKU Checkout (QRIS / Portal)</dt><dd>{doku.checkout_enabled ? (doku.checkout_credentials_present ? 'Aktif · Kredensial tersedia' : 'Aktif · Kredensial belum diisi') : 'Nonaktif'}</dd></div>
            <div><dt>DOKU SNAP Virtual Account</dt><dd>{doku.snap_enabled ? (doku.snap_credentials_present ? 'Aktif · Kredensial tersedia' : 'Aktif · Kredensial belum diisi') : 'Nonaktif / Opsional'}</dd></div>
            <div><dt>Order menunggu stok (PAID_AWAITING_STOCK)</dt><dd>{data.awaiting_stock_count}</dd></div>
          </dl>
        </section>

        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2>Antrean Outbox Notifikasi (SQLite)</h2>
              <p>Ketahanan pengiriman pesan WhatsApp terlepas dari restart</p>
            </div>
            <Badge value="DURABLE" />
          </div>
          {Object.keys(data.outbox_stats).length === 0 ? (
            <Empty title="Belum ada catatan outbox">Outbox akan mencatat status antrean saat order diproses.</Empty>
          ) : (
            <dl className="detail-grid">
              {Object.entries(data.outbox_stats).map(([statusKey, count]) => (
                <div key={statusKey}>
                  <dt>{statusKey}</dt>
                  <dd className="mono">{count} pesan</dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      </div>

      {/* Incident Alerts */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2><AlertTriangle size={18} style={{ display: 'inline', marginRight: 6 }} />Peringatan Insiden & Kesiapan Operasional</h2>
            <p>Deteksi otomatis anomali stok, auth Ruijie, dan status emergency switch AI</p>
          </div>
          <span className="count-pill">{data.incident_alerts.length} peringatan</span>
        </div>
        {data.incident_alerts.length === 0 ? (
          <Empty title="Tidak ada insiden aktif">Seluruh pemeriksaan internal dalam batas normal.</Empty>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Tingkat</th>
                  <th>Kode</th>
                  <th>Pesan Teknis</th>
                </tr>
              </thead>
              <tbody>
                {data.incident_alerts.map((alert, idx) => (
                  <tr key={idx}>
                    <td><Badge value={alert.severity} /></td>
                    <td className="mono">{alert.code}</td>
                    <td>{alert.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Refund Audit Ledger */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2><RotateCcw size={18} style={{ display: 'inline', marginRight: 6 }} />Ledger Audit Pengembalian Dana (Refunds)</h2>
            <p>Seluruh transisi refund wajib terverifikasi referensi & bukti settlement</p>
          </div>
          <span className="count-pill">{data.refunds.length} entri terakhir</span>
        </div>
        {data.refunds.length === 0 ? (
          <Empty title="Belum ada transaksi refund">Tidak ada permintaan atau penyelesaian refund yang tercatat.</Empty>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>ID Refund</th>
                  <th>Pesanan</th>
                  <th>Nominal</th>
                  <th>Aksi</th>
                  <th>Transisi Status</th>
                  <th>Operator</th>
                  <th>Waktu (WIB)</th>
                </tr>
              </thead>
              <tbody>
                {data.refunds.map((ref) => (
                  <tr key={ref.refund_id}>
                    <td className="mono">{ref.refund_id}</td>
                    <td className="mono">#{shortId(ref.order_id)}</td>
                    <td className="amount">{rupiah(ref.amount_idr)}</td>
                    <td><Badge value={ref.action} /></td>
                    <td className="mono">{ref.status_transition}</td>
                    <td>{ref.operator_id}</td>
                    <td>{dateTime(ref.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Operator & Inventory Audit Logs */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2><FileText size={18} style={{ display: 'inline', marginRight: 6 }} />Log Audit Operasional & Inventaris</h2>
            <p>Catatan perubahan stok, reservasi, dan penugasan tanpa mengekspos kode voucher mentah</p>
          </div>
          <span className="count-pill">{data.audit_logs.length} entri terakhir</span>
        </div>
        {data.audit_logs.length === 0 ? (
          <Empty title="Belum ada log audit inventaris" />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Waktu (WIB)</th>
                  <th>Aksi</th>
                  <th>Paket</th>
                  <th>Pesanan</th>
                  <th>Operator</th>
                  <th>Keterangan</th>
                </tr>
              </thead>
              <tbody>
                {data.audit_logs.map((log) => (
                  <tr key={log.audit_id}>
                    <td>{dateTime(log.created_at)}</td>
                    <td><Badge value={log.action} /></td>
                    <td className="mono">{log.package_code}</td>
                    <td className="mono">{log.order_id}</td>
                    <td>{log.operator_id}</td>
                    <td>{log.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {pilot && (
        <section className="panel" aria-label="Konsol Pilot WhatsApp M32">
          <div className="panel-heading">
            <div>
              <h2>Status Konsol Pilot WhatsApp (M32)</h2>
              <p>Otorisasi pilot terbatas, budget pesan, sandbox payment, dan status emergency stop (read-only)</p>
            </div>
            <Badge value={pilot.emergency_stop_active ? 'STOP_ACTIVE' : 'GUARDED'} />
          </div>
          <dl className="detail-grid">
            <div><dt>Mode Adapter</dt><dd className="mono">{pilot.adapter_health?.mode ?? 'MOCK'}</dd></div>
            <div><dt>Pembayaran / Ruijie</dt><dd className="mono">{pilot.payment_sandbox_status?.doku_mode ?? 'sandbox'} / {pilot.ruijie_mock_status?.ruijie_mode ?? 'mock'}</dd></div>
            <div><dt>Otorisasi Historis M30.4</dt><dd className="mono">{pilot.trial_authorization?.historical_m30_4?.status ?? 'EXHAUSTED'}</dd></div>
            <div><dt>Otorisasi Pilot Baru</dt><dd>{pilot.trial_authorization?.requires_fresh_operator_approval ? 'Menunggu Persetujuan Baru Operator' : 'Terdaftar'}</dd></div>
            <div><dt>Sender / Recipient Diizinkan</dt><dd className="mono">{pilot.allowed_sender_masked ?? '-'} / {pilot.allowed_recipient_masked ?? '-'}</dd></div>
            <div><dt>Budget Pesan Keluar</dt><dd className="mono">{pilot.consumed_outbound_messages} / {pilot.max_outbound_messages}</dd></div>
          </dl>
        </section>
      )}
    </div>
  )
}
