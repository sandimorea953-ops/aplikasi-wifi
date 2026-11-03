export function maskMac(value: string) {
  if (/^[0-9a-f]{2}:\*\*:\*\*:\*\*:[0-9a-f]{2}:[0-9a-f]{2}$/i.test(value)) return value.toUpperCase()
  if (!/^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$/i.test(value)) return 'Tidak tersedia'
  const b = value.toUpperCase().split(':')
  return `${b[0]}:**:**:**:${b[4]}:${b[5]}`
}
export const associationLabel = (value: string) => value === 'ASSOCIATION_VERIFIED_MOCK' ? 'Relasi terverifikasi (Simulasi)' : 'Relasi belum terverifikasi'
export const deviceStatusLabel = (value: string) => ({ ONLINE: 'Online', OFFLINE: 'Offline' }[value] || 'Tidak diketahui')
// Only for inventory lifecycle states, never device online/offline status.
export const inventoryStatusLabel = (value: string | null) => value === 'AVAILABLE' ? 'Tersedia' : (value || '-')

export const sourceLabel = (value: string | undefined) => value === 'MOCK' ? 'SIMULASI / MOCK' : value === 'DATABASE' ? 'Database lokal (bukan bukti Production)' : 'Asal data belum tersedia'
