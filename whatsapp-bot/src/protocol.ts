export interface Package { code: string; price_idr: number; quota_mb: number; duration_minutes: number; max_devices: number; display_name: string; shared_quota: boolean; mock_only: boolean }
export interface Session { id: string; token: string; label: string }
export interface Snapshot { simulation: true; flow: 'VOUCHER'; greeting: string; ownership_count: number; state: string; label: string; warning: string; history: { id: string; role: 'customer' | 'bot'; text: string; delivery_status?: string }[]; order: null | { order_id: string; voucher_id: string | null; package_code: string; amount_idr: number; order_status: string; payment_status: string; stage: string; kind: 'VOUCHER_PURCHASE'; allocation_source: string | null } }
export const price = (amount: number) => new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(amount)
export const duration = (minutes: number) => minutes < 1440 ? `${minutes / 60} jam` : `${minutes / 1440} hari`
export function requestId() { return crypto.randomUUID().replaceAll('-', '') }
let key = ''
export function authenticate(value: string) { key = value }
export async function api<T>(path: string, session?: Session, body?: unknown, acceptRecoveryReceipt = false): Promise<T> {
  const response = await fetch('/api/bot' + path, { method: body === undefined ? 'GET' : 'POST', headers: { Authorization: 'Bearer ' + key, ...(session ? { 'X-Bot-Session': session.token } : {}), ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) }, body: body === undefined ? undefined : JSON.stringify(body), credentials: 'omit', cache: 'no-store', redirect: 'error' })
  if (!response.ok && acceptRecoveryReceipt && [409, 429, 503].includes(response.status)) { const receipt = await response.json() as { mode?: string; result?: string }; if (receipt.mode === 'MOCK' && typeof receipt.result === 'string') return receipt as T; throw new Error('Pemulihan mock ditolak; periksa konfigurasi dan kepemilikan.') }
  if (!response.ok) throw new Error(response.status === 401 ? 'Kunci operator tidak valid.' : response.status === 403 ? 'Akses atau bukti kepemilikan ditolak.' : response.status === 409 ? 'Transisi atau referensi berkonflik. Segarkan status sebelum mencoba lagi.' : response.status === 429 ? 'Batas verifikasi tercapai. Gunakan handoff admin.' : response.status === 503 ? 'Mock belum tersedia atau proses gagal. Retry dengan referensi yang sama.' : 'Permintaan ditolak. Periksa input dan konfigurasi lokal.')
  return response.json() as Promise<T>
}
