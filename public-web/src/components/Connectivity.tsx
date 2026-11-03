import { Laptop, Radio, Smartphone, Wifi } from 'lucide-react'

export function Connectivity() {
  return <div className="connectivity" aria-hidden="true">
    <div className="visual-grid" /><div className="orbit orbit-outer" /><div className="orbit orbit-inner" />
    <svg className="connection-lines" viewBox="0 0 560 470" fill="none"><path d="M130 100 Q280 50 280 235 T445 350M100 330 Q110 235 280 235 T460 120" stroke="currentColor" strokeWidth="1" strokeDasharray="5 6" /></svg>
    <div className="signal-hub"><div className="hub-light" /><Wifi size={82} strokeWidth={1.3} /><span>BiConnect</span><small>YOUR EVERYDAY CONNECTION</small></div>
    <div className="device device-laptop"><Laptop size={26} /><span>Untuk aktivitasmu</span></div>
    <div className="device device-phone"><Smartphone size={26} /><span>Satu perangkat</span></div>
    <div className="device device-router"><Radio size={24} /></div>
    <div className="speed-chip"><span className="signal-bars"><i /><i /><i /><i /></span><div><strong>5 <small>Mbps</small></strong><span>Maksimum profil hotspot</span></div></div>
    <div className="quota-chip"><span>KUOTA SESUAI KEBUTUHAN</span><strong>2 GB <span>—</span> 80 GB</strong></div>
    <div className="visual-caption"><span />Pilih kuota. Tentukan masa aktifnya.</div>
  </div>
}
