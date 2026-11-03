import { MapPin, Wifi } from 'lucide-react'
import { COVERAGE, whatsAppUrl } from '../config/business'

export function Coverage() {
  return <section className="container coverage-section" aria-labelledby="coverage-title">
    <div className="coverage-panel">
      <div><span className="eyebrow">CAKUPAN LAYANAN</span><h2 id="coverage-title"><MapPin size={26} aria-hidden="true" />{COVERAGE.area}</h2><p>{COVERAGE.service}. {COVERAGE.reach}</p></div>
      <div className="coverage-check"><Wifi size={28} aria-hidden="true" /><p>Pastikan perangkat berada dalam jangkauan hotspot sebelum menggunakan paket.</p><a className="text-link" href={whatsAppUrl(`Halo BiConnect, saya ingin memastikan jangkauan sinyal Wi-Fi di area ${COVERAGE.area} sebelum membeli paket.`)} target="_blank" rel="noopener noreferrer">Tanyakan cakupan melalui WhatsApp</a></div>
      <p className="coverage-note">{COVERAGE.note}</p>
    </div>
  </section>
}
