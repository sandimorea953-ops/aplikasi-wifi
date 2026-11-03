// Display-only helpers. UNKNOWN is never converted to a numeric zero.
export function quantity(value: number | null | undefined, unit = '') {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value.toLocaleString('id-ID') + (unit ? ' ' + unit : '') : 'Belum tersedia'
}
export function progress(total: number | null, used: number | null) {
  return total !== null && used !== null && Number.isFinite(total) && Number.isFinite(used) && total > 0 && used >= 0 && used <= total ? { total, used } : null
}
export function statusLabel(value: string) {
  return ({ UNUSED: 'Belum digunakan', IN_USE: 'Sedang digunakan', EXPIRED: 'Kedaluwarsa', UNKNOWN: 'Belum tersedia', SUCCESS: 'Berhasil', PENDING: 'Menunggu pembayaran', FAILED: 'Gagal', DELIVERED: 'Terkirim (simulasi)', DELIVERY_PENDING: 'Menunggu pengiriman', DELIVERY_FAILED: 'Pengiriman gagal' } as Record<string, string>)[value] ?? 'Belum tersedia'
}
export function purchaseDate(value: string | null | undefined) {
  if (!value || !Number.isFinite(Date.parse(value))) return 'Tanggal belum tersedia'
  return new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Jakarta' }).format(new Date(value)) + ' WIB'
}
