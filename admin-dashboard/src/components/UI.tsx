import { useEffect, useRef, type ReactNode } from 'react'
import { AlertCircle, RefreshCw, X } from 'lucide-react'
import { statusLabel } from '../lib/format'

export function Badge({ value }: { value: string }) { return <span className={`badge badge-${value.toLowerCase()}`}>{statusLabel(value)}</span> }
export function Empty({ title = 'Belum ada data', children }: { title?: string; children?: ReactNode }) { return <div className="empty-state"><span>∅</span><h3>{title}</h3><p>{children || 'Data akan muncul setelah tercatat dan diverifikasi oleh backend.'}</p></div> }
export function Loading() { return <div className="loading-state" role="status"><RefreshCw className="spin" size={20} /> Memuat data dari backend…</div> }
export function ErrorState({ message, retry }: { message: string; retry: () => void }) { return <div className="error-state" role="alert"><AlertCircle size={20} /><div><strong>Data belum dapat dimuat</strong><p>{message}</p><button onClick={retry}>Coba lagi</button></div></div> }
export function Modal({ title, children, close, className = "", eyebrow = "DETAIL PESANAN" }: { title: string; children: ReactNode; close: () => void; className?: string; eyebrow?: string }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { const previous = document.activeElement as HTMLElement | null; ref.current?.showModal(); return () => { previous?.focus() } }, [])
  return <dialog ref={ref} className={`detail-modal ${className}`} onClose={close} aria-labelledby="detail-title" onClick={event => { if (event.target === event.currentTarget) ref.current?.close() }}><div className="modal-title"><div><span className="eyebrow">{eyebrow}</span><h2 id="detail-title">{title}</h2></div><button className="icon-button" aria-label="Tutup detail" onClick={() => ref.current?.close()}><X /></button></div>{children}</dialog>
}
