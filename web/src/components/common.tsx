import type { ReactNode } from 'react'
import type { RunStatus } from '../api/types'
import { STATUS, type Tone } from '../lib/format'

export function StatusPill({ status }: { status: RunStatus }) {
  const { label, tone } = STATUS[status]
  return (
    <span className={`pill pill-${tone}`}>
      {(status === 'running' || status === 'queued') && <span className="pulse" aria-hidden />}
      {label}
    </span>
  )
}

export function Notice({ tone, title, children }: { tone: Tone; title?: string; children: ReactNode }) {
  return (
    <div className={`notice notice-${tone}`} role={tone === 'bad' ? 'alert' : 'status'}>
      {title && <strong>{title}</strong>}
      <div>{children}</div>
    </div>
  )
}

export function Spinner({ label }: { label: string }) {
  return <span className="spinner" role="status" aria-label={label} />
}
