// Public business contact confirmed by the owner. Never put credentials here.
export const BUSINESS_WHATSAPP = '6285121114667'
export const BUSINESS_WHATSAPP_NATIONAL = `0${BUSINESS_WHATSAPP.slice(2)}`

export const COVERAGE = {
  area: 'Batalyon B Pelopor',
  service: 'Internet hotspot berbasis jaringan Wi-Fi',
  reach: 'Layanan hanya dapat digunakan dalam area yang terjangkau sinyal Wi-Fi BiConnect.',
  note: 'Nama lokasi hanya menunjukkan cakupan Wi-Fi BiConnect, bukan pernyataan afiliasi dengan pengelola lokasi.',
} as const

export function whatsAppUrl(message?: string): string {
  const base = `https://wa.me/${BUSINESS_WHATSAPP}`
  return message ? `${base}?text=${encodeURIComponent(message)}` : base
}
