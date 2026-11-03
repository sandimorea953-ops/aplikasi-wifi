import catalog from './catalog.json'
export type InternetPackage = (typeof catalog)[number]
export const packages: InternetPackage[] = catalog
export const price = (amount: number) => `Rp${amount.toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')}`
export const quota = (item: InternetPackage) => item.quota_mb / 1024
export const duration = (item: InternetPackage) => item.duration_minutes < 1440 ? `${item.duration_minutes / 60} jam` : `${item.duration_minutes / 1440} hari`
export function orderMessage(item: InternetPackage) {
  return `Halo BiConnect, saya ingin memesan paket ${item.code}: ${quota(item)} GB, masa aktif ${duration(item)}, harga ${price(item.price_idr)}. Mohon informasi cakupan hotspot dan instruksi pembeliannya.`
}
