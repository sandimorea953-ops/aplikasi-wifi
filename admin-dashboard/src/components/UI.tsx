import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AlertCircle, Check, Copy, RefreshCw, X } from 'lucide-react'
import { statusLabel } from '../lib/format'

export function Badge({ value, tone }: { value: string; tone?: 'success' | 'warning' | 'danger' | 'info' | 'neutral' }) {
  const norm = value.toLowerCase().replace(/\s+/g, '_')
  const toneClass = tone ? `badge-${tone}` : `badge-${norm}`
  return (
    <span className={`badge ${toneClass}`} title={value}>
      <span className="badge-dot" />
      {statusLabel(value)}
    </span>
  )
}

export function Empty({ title = 'Belum ada data', children }: { title?: string; children?: ReactNode }) {
  return (
    <div className="empty-state">
      <div className="empty-icon-box">
        <span aria-hidden="true">∅</span>
      </div>
      <h3>{title}</h3>
      <p>{children || 'Data akan muncul setelah tercatat dan diverifikasi oleh backend.'}</p>
    </div>
  )
}

export function Loading() {
  return (
    <div className="loading-state" role="status" aria-live="polite">
      <RefreshCw className="spin" size={18} aria-hidden="true" />
      <span>Memuat data dari backend…</span>
    </div>
  )
}

export function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div className="error-state" role="alert">
      <AlertCircle size={20} className="error-icon" aria-hidden="true" />
      <div className="error-body">
        <strong>Data belum dapat dimuat</strong>
        <p>{message}</p>
        <button type="button" onClick={retry} className="error-retry-btn">
          Coba lagi
        </button>
      </div>
    </div>
  )
}

export function Modal({
  title,
  children,
  close,
  className = '',
  eyebrow = 'DETAIL PESANAN',
}: {
  title: string
  children: ReactNode
  close: () => void
  className?: string
  eyebrow?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const dialog = ref.current
    if (dialog && !dialog.open) {
      dialog.showModal()
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        close()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      if (dialog && dialog.open) {
        dialog.close()
      }
      previous?.focus()
    }
  }, [close])

  return (
    <dialog
      ref={ref}
      className={`detail-modal ${className}`}
      onClose={close}
      aria-labelledby="detail-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          close()
        }
      }}
    >
      <div className="modal-title">
        <div>
          <span className="eyebrow">{eyebrow}</span>
          <h2 id="detail-title">{title}</h2>
        </div>
        <button className="icon-button" aria-label="Tutup detail" onClick={close}>
          <X size={18} />
        </button>
      </div>
      {children}
    </dialog>
  )
}

export function CopyButton({ text, label = 'Salin' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false)
  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // fallback
    }
  }
  return (
    <button
      type="button"
      className="copy-btn"
      onClick={handleCopy}
      title={`${label}: ${text}`}
      aria-label={`${label} ${text}`}
    >
      {copied ? <Check size={12} className="copy-success" /> : <Copy size={12} />}
      <span className="sr-only">{copied ? 'Tersalin' : label}</span>
    </button>
  )
}

export function Tabs<T extends string>({
  items,
  active,
  onChange,
}: {
  items: { id: T; label: string; count?: number | string; badge?: string }[]
  active: T
  onChange: (id: T) => void
}) {
  return (
    <div className="tabs-container" role="tablist">
      {items.map((item) => {
        const isSelected = item.id === active
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={isSelected}
            className={`tab-item ${isSelected ? 'is-active' : ''}`}
            onClick={() => onChange(item.id)}
          >
            <span>{item.label}</span>
            {item.count !== undefined && <span className="tab-count">{item.count}</span>}
            {item.badge && <span className="tab-badge">{item.badge}</span>}
          </button>
        )
      })}
    </div>
  )
}
