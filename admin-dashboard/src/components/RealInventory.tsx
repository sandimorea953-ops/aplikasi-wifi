import { useEffect, useState } from 'react'
import { AlertCircle, AlertTriangle, Archive, CheckCircle2, Database, History, Layers, Lock, RefreshCw, ShieldCheck, Ticket } from 'lucide-react'
import { get } from '../lib/api'
import { dateTime, rupiah, shortId } from '../lib/format'
import type { RealInventoryResponse } from '../lib/types'
import { Badge, Empty, ErrorState, Loading } from './UI'

export function RealInventory({ refresh, retry }: { refresh: number; retry?: () => void }) {
  const [data, setData] = useState<RealInventoryResponse | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    setData(null)
    get<RealInventoryResponse>('/real-inventory', controller.signal)
      .then((res) => setData(res))
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err?.message || 'Gagal memuat real inventory dari backend.')
        }
      })
    return () => controller.abort()
  }, [refresh, revision])

  if (error) return <ErrorState message={error} retry={retry || (() => setRevision((v) => v + 1))} />
  if (!data) return <Loading />

  const totals = data.totals
  const lowStockPackages = data.packages.filter((p) => p.available < 5)

  return (
    <div className="space-y-6">
      {/* Safety & Stop-Sale Notice */}
      <div className="info-banner" style={{ borderLeft: '4px solid #f59e0b', background: '#fffbeb' }}>
        <ShieldCheck size={20} style={{ color: '#d97706', flexShrink: 0 }} />
        <div>
          <strong style={{ color: '#92400e', display: 'block', marginBottom: 2 }}>
            STOP-SALE ENFORCEMENT AKTIF · GUDANG VOUCHER RIIL TERKUNCI AMAN
          </strong>
          <p style={{ color: '#78350f', margin: 0 }}>
            Voucher riil resmi Ruijie Cloud tersimpan terenkripsi AES-256-GCM pada database produksi (<code>/var/lib/biconnect/customer_vault.sqlite</code>).
            Seluruh transaksi penjualan dan penerbitan voucher ke publik diblokir non-destruktif sampai gerbang produksi dibuka secara resmi.
          </p>
        </div>
      </div>

      {/* KPI Metrics Grid */}
      <div className="metrics-grid">
        <article className="metric">
          <div className="metric-top">
            <span>Total Real Inventory</span>
            <span className="metric-icon blue"><Ticket size={19} /></span>
          </div>
          <strong>{totals.total}</strong>
          <p>Total voucher riil terdaftar di vault</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Stok Tersedia (Ready)</span>
            <span className="metric-icon teal"><CheckCircle2 size={19} /></span>
          </div>
          <strong style={{ color: '#0d9488' }}>{totals.available}</strong>
          <p>Status AVAILABLE siap dipasarkan</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Dialokasikan (Reserved)</span>
            <span className="metric-icon amber"><Lock size={19} /></span>
          </div>
          <strong>{totals.reserved}</strong>
          <p>Status RESERVED dalam antrean checkout</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Diterbitkan (Issued)</span>
            <span className="metric-icon violet"><Archive size={19} /></span>
          </div>
          <strong>{totals.issued}</strong>
          <p>Telah diserahkan ke pelanggan</p>
        </article>

        <article className="metric">
          <div className="metric-top">
            <span>Dikarantina / Invalid</span>
            <span className="metric-icon blue"><AlertCircle size={19} /></span>
          </div>
          <strong>{totals.invalid + totals.quarantined}</strong>
          <p>0 voucher bermasalah atau rusak</p>
        </article>
      </div>

      {/* Low Stock Warning Banner if applicable */}
      {lowStockPackages.length > 0 && (
        <aside className="panel" style={{ borderLeft: '4px solid #3b82f6', background: '#eff6ff' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <AlertTriangle size={20} style={{ color: '#2563eb', flexShrink: 0 }} />
            <div>
              <strong style={{ color: '#1e40af' }}>
                Perhatian Kuota Stok Pilot ({lowStockPackages.length} Paket &lt; 5 Voucher)
              </strong>
              <p style={{ color: '#1e3a8a', margin: '4px 0 0 0', fontSize: '0.9rem' }}>
                Paket dalam batch pilot M17 diimpor sebanyak 4 voucher per paket. Sebelum mengaktifkan penjualan publik secara masif, pastikan operator mempersiapkan batch impor lanjutan.
              </p>
            </div>
          </div>
        </aside>
      )}

      {/* 10-Package Inventory Table */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Katalog 10 Paket BOT &amp; Status Stok Riil</h2>
            <p>Rincian kuota, durasi, batas perangkat, kecepatan profil (5 Mbps), dan ketersediaan voucher</p>
          </div>
          <Badge value="DATABASE · AES-256-GCM" />
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Paket</th>
                <th>Kode Ruijie</th>
                <th>Harga</th>
                <th>Kuota / Masa Aktif</th>
                <th>Profil Kecepatan</th>
                <th>Batas Device</th>
                <th style={{ textAlign: 'center' }}>Tersedia</th>
                <th style={{ textAlign: 'center' }}>Reserved</th>
                <th style={{ textAlign: 'center' }}>Issued</th>
                <th style={{ textAlign: 'center' }}>Total</th>
                <th>Status Stok</th>
              </tr>
            </thead>
            <tbody>
              {data.packages.map((pkg) => {
                const durationLabel =
                  pkg.duration_minutes < 1440
                    ? `${Math.round(pkg.duration_minutes / 60)} Jam`
                    : `${Math.round(pkg.duration_minutes / 1440)} Hari`
                const quotaLabel = `${Math.round(pkg.quota_mb / 1024)} GB`
                const stockStatus =
                  pkg.available === 0
                    ? { label: 'HABIS', tone: 'danger' }
                    : pkg.available < 5
                    ? { label: 'STOK PILOT', tone: 'amber' }
                    : { label: 'TERSEDIA', tone: 'teal' }

                return (
                  <tr key={pkg.package_code}>
                    <td>
                      <strong>{pkg.display_name}</strong>
                    </td>
                    <td>
                      <code className="mono">{pkg.package_code}</code>
                    </td>
                    <td className="amount">{rupiah(pkg.price_idr)}</td>
                    <td>{quotaLabel} / {durationLabel}</td>
                    <td>{pkg.speed_mbps} Mbps Up/Down</td>
                    <td>{pkg.max_devices} Perangkat</td>
                    <td style={{ textAlign: 'center', fontWeight: 'bold', color: pkg.available > 0 ? '#0d9488' : '#ef4444' }}>
                      {pkg.available}
                    </td>
                    <td style={{ textAlign: 'center' }}>{pkg.reserved}</td>
                    <td style={{ textAlign: 'center' }}>{pkg.assigned}</td>
                    <td style={{ textAlign: 'center', fontWeight: '600' }}>{pkg.total}</td>
                    <td>
                      <Badge value={stockStatus.label} />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Automated Replenishment & Staging Management (M21) */}
      {data.replenishment && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2><RefreshCw size={18} style={{ display: 'inline', marginRight: 6 }} />Otomasi Replenishment Voucher &amp; Staging (M21)</h2>
              <p>Perhitungan ambang batas stok otomatis, usulan replenishment batch, kuota harian, dan gudang isolasi staging</p>
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <Badge value={data.replenishment.live_writes_disabled ? "LIVE WRITES DISABLED" : "ACTIVE"} />
              <Badge value={data.replenishment.circuit_breaker_status} />
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12, margin: '12px 0 16px' }}>
            <div style={{ padding: '12px 14px', borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
              <div style={{ fontSize: '0.8rem', color: '#64748b', fontWeight: 600 }}>GERBANG PEMBUATAN RIIL</div>
              <div style={{ fontSize: '1.1rem', fontWeight: 700, color: data.replenishment.live_writes_disabled ? '#059669' : '#dc2626', marginTop: 4 }}>
                {data.replenishment.live_writes_disabled ? "TERKUNCI AMAN (GATED)" : "AKTIF"}
              </div>
              <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: 2 }}>Zero live write requests permitted</div>
            </div>

            <div style={{ padding: '12px 14px', borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
              <div style={{ fontSize: '0.8rem', color: '#64748b', fontWeight: 600 }}>CIRCUIT BREAKER</div>
              <div style={{ fontSize: '1.1rem', fontWeight: 700, color: '#2563eb', marginTop: 4 }}>
                {data.replenishment.circuit_breaker_status}
              </div>
              <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: 2 }}>Failure threshold: 3 · Cooldown: 3600s</div>
            </div>

            <div style={{ padding: '12px 14px', borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
              <div style={{ fontSize: '0.8rem', color: '#64748b', fontWeight: 600 }}>KUOTA HARIAN PEMBUATAN</div>
              <div style={{ fontSize: '1.1rem', fontWeight: 700, color: '#0f172a', marginTop: 4 }}>
                {data.replenishment.daily_created_count} / {data.replenishment.daily_creation_limit}
              </div>
              <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: 2 }}>Reset otomatis tengah malam UTC</div>
            </div>

            <div style={{ padding: '12px 14px', borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
              <div style={{ fontSize: '0.8rem', color: '#64748b', fontWeight: 600 }}>GUDANG STAGING TERISOLASI</div>
              <div style={{ fontSize: '1.1rem', fontWeight: 700, color: '#7c3aed', marginTop: 4 }}>
                {data.replenishment.staged_vouchers.length} Voucher
              </div>
              <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: 2 }}>{data.replenishment.pending_approvals_count} belum disetujui impor</div>
            </div>
          </div>

          <h3 style={{ fontSize: '0.95rem', fontWeight: 600, color: '#1e293b', margin: '16px 0 8px' }}>
            Usulan Replenishment Per Paket (Ambang Batas &amp; Kapasitas Maksimal)
          </h3>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Paket</th>
                  <th>Stok Riil (Tersedia / Min / Max)</th>
                  <th style={{ textAlign: 'center' }}>Staging</th>
                  <th style={{ textAlign: 'center' }}>Usulan Batch</th>
                  <th>Urgensi</th>
                  <th>Mapping Ruijie (Group / Profile)</th>
                  <th>Catatan Sistem</th>
                </tr>
              </thead>
              <tbody>
                {data.replenishment.proposals.map((pr) => {
                  let urgencyBadge = '#059669'
                  if (pr.urgency === 'CRITICAL') urgencyBadge = '#dc2626'
                  else if (pr.urgency === 'WARNING') urgencyBadge = '#d97706'

                  return (
                    <tr key={pr.package_code}>
                      <td>
                        <strong>{pr.display_name}</strong>
                        <div style={{ fontSize: '0.75rem', color: '#64748b' }}>{pr.package_code}</div>
                      </td>
                      <td>
                        <span style={{ fontWeight: 600, color: pr.current_available_stock <= pr.low_stock_threshold ? '#dc2626' : '#0f172a' }}>
                          {pr.current_available_stock}
                        </span>
                        <span style={{ color: '#64748b', fontSize: '0.8rem' }}> / min {pr.low_stock_threshold} / cap {pr.max_inventory_cap}</span>
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <span style={{ fontWeight: 600, color: pr.staged_stock > 0 ? '#7c3aed' : '#94a3b8' }}>
                          {pr.staged_stock}
                        </span>
                      </td>
                      <td style={{ textAlign: 'center', fontWeight: 700 }}>
                        {pr.proposed_quantity > 0 ? (
                          <span style={{ color: '#2563eb' }}>+{pr.proposed_quantity}</span>
                        ) : (
                          <span style={{ color: '#94a3b8' }}>0</span>
                        )}
                      </td>
                      <td>
                        <span
                          style={{
                            display: 'inline-block',
                            padding: '2px 8px',
                            borderRadius: 12,
                            fontSize: '0.75rem',
                            fontWeight: 700,
                            color: '#fff',
                            background: urgencyBadge,
                          }}
                        >
                          {pr.urgency}
                        </span>
                      </td>
                      <td>
                        <code style={{ fontSize: '0.75rem' }}>G:{pr.user_group_id}</code>
                        <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>P:{pr.auth_profile_id.slice(0, 8)}...</div>
                      </td>
                      <td style={{ fontSize: '0.8rem', color: '#475569' }}>
                        {pr.notes}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {/* Staged Vouchers Holding Vault */}
          <h3 style={{ fontSize: '0.95rem', fontWeight: 600, color: '#1e293b', margin: '24px 0 8px' }}>
            <Layers size={16} style={{ display: 'inline', marginRight: 6 }} />
            Voucher Staging Terisolasi (Airgapped Holding Store · Non-Sellable)
          </h3>
          {data.replenishment.staged_vouchers.length === 0 ? (
            <div style={{ padding: '16px', textAlign: 'center', color: '#64748b', background: '#f8fafc', borderRadius: 8, border: '1px dashed #cbd5e1' }}>
              Tidak ada voucher dalam holding staging. Seluruh voucher tersimpan aman dalam database utama.
            </div>
          ) : (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Staging ID</th>
                    <th>Paket</th>
                    <th>Provider UUID</th>
                    <th>Kode Masked</th>
                    <th>SHA-256 Hash</th>
                    <th>Status Staging</th>
                    <th>Keamanan Komersial</th>
                    <th>Waktu Dibuat (WIB)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.replenishment.staged_vouchers.map((sv) => (
                    <tr key={sv.staging_id}>
                      <td><code style={{ fontWeight: 600 }}>{sv.staging_id}</code></td>
                      <td><strong>{sv.package_code}</strong></td>
                      <td><code style={{ fontSize: '0.75rem' }}>{sv.provider_uuid}</code></td>
                      <td><span className="code-pill">{sv.masked_code}</span></td>
                      <td><code style={{ fontSize: '0.75rem' }}>{shortId(sv.code_hash)}</code></td>
                      <td>
                        <Badge value={sv.status} />
                      </td>
                      <td>
                        <span style={{ fontSize: '0.75rem', fontWeight: 600, color: '#059669', background: '#ecfdf5', padding: '2px 8px', borderRadius: 4 }}>
                          AIRGAPPED · NON-SELLABLE
                        </span>
                      </td>
                      <td>{dateTime(sv.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Batch History & Audit Ledger Grid */}
      <div className="overview-grid">
        {/* Batch History Panel */}
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2><Database size={18} style={{ display: 'inline', marginRight: 6 }} />Riwayat Batch Impor (Provenance)</h2>
              <p>Audit batch voucher riil resmi yang berhasil diverifikasi dan diimpor</p>
            </div>
            <Badge value={`${data.batch_history.length} BATCH`} />
          </div>

          {data.batch_history.length === 0 ? (
            <Empty title="Belum ada riwayat batch" />
          ) : (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Batch ID</th>
                    <th>Jumlah</th>
                    <th>Waktu Impor (WIB)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.batch_history.map((batch) => (
                    <tr key={batch.batch_id}>
                      <td>
                        <strong className="mono">{batch.batch_id}</strong>
                      </td>
                      <td>{batch.total_count} voucher</td>
                      <td>{dateTime(batch.imported_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Security & Cryptography Note */}
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2><ShieldCheck size={18} style={{ display: 'inline', marginRight: 6 }} />Integritas Kriptografis &amp; Vault</h2>
              <p>Jaminan keamanan kredensial voucher produksi</p>
            </div>
            <Badge value="ENCRYPTED" />
          </div>

          <div style={{ padding: '8px 0', fontSize: '0.92rem', lineHeight: '1.6' }}>
            <p>
              <strong>Zero Plaintext Exposure:</strong> Kredensial voucher Ruijie Cloud dienkripsi secara simetris menggunakan <strong>AES-256-GCM</strong> dengan kunci <code>VAULT_SECRET_KEY</code> yang disimpan aman di environment VPS.
            </p>
            <p>
              <strong>Blind Indexing:</strong> Pemeriksaan duplikasi menggunakan HMAC-SHA256 (<code>code_hash</code>), sehingga tidak memerlukan dekripsi massal saat verifikasi keunikan batch.
            </p>
            <p>
              <strong>Audit Trail Mandatori:</strong> Setiap pergerakan status (IMPORT, RESERVE, ASSIGN, CANCEL) tercatat secara permanen di tabel <code>inventory_audit_ledger</code> dengan timestamp, ID operator, dan alasan bisnis.
            </p>
          </div>
        </section>
      </div>

      {/* Masked Inventory Sample Table */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2><Ticket size={18} style={{ display: 'inline', marginRight: 6 }} />Daftar Voucher Riil Terenkripsi (Masked Codes)</h2>
            <p>25 voucher terakhir dalam gudang; kode disamarkan dan password tidak pernah ditransmisikan</p>
          </div>
          <Badge value="MASKED VIEW" />
        </div>

        {data.recent_items.length === 0 ? (
          <Empty title="Belum ada item voucher" />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Inventory ID</th>
                  <th>Paket</th>
                  <th>Kode Voucher (Disamarkan)</th>
                  <th>Status</th>
                  <th>Order Terkait</th>
                  <th>Waktu Dibuat (WIB)</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_items.map((item) => (
                  <tr key={item.inventory_id}>
                    <td className="mono">{shortId(item.inventory_id)}</td>
                    <td>
                      <code className="mono">{item.package_code}</code>
                    </td>
                    <td>
                      <strong className="mono">{item.masked_voucher_code}</strong>
                    </td>
                    <td>
                      <Badge value={item.status} />
                    </td>
                    <td className="mono">{item.assigned_order_id !== '-' ? shortId(item.assigned_order_id) : '-'}</td>
                    <td>{dateTime(item.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Recent Inventory Audit Logs */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2><History size={18} style={{ display: 'inline', marginRight: 6 }} />Log Audit Mutasi Inventory Terbaru</h2>
            <p>25 mutasi terakhir pada gudang voucher riil untuk kepatuhan operasional</p>
          </div>
          <Badge value="AUDIT TRAIL" />
        </div>

        {data.audit_logs.length === 0 ? (
          <Empty title="Belum ada riwayat audit mutasi" />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Waktu (WIB)</th>
                  <th>Aksi</th>
                  <th>Paket</th>
                  <th>Status Sebelum / Sesudah</th>
                  <th>Operator</th>
                  <th>Alasan / Keterangan</th>
                </tr>
              </thead>
              <tbody>
                {data.audit_logs.map((log) => (
                  <tr key={log.ledger_id}>
                    <td>{dateTime(log.created_at)}</td>
                    <td>
                      <Badge value={log.action} />
                    </td>
                    <td>
                      <code className="mono">{log.package_code}</code>
                    </td>
                    <td>
                      {log.before_status ?? '-'} &rarr; {log.after_status ?? '-'}
                    </td>
                    <td>
                      <strong>{log.operator_id}</strong>
                    </td>
                    <td>{log.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
