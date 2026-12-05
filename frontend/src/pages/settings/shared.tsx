import { ShieldOff } from 'lucide-react'
import type { ReactNode } from 'react'
import { EmptyState } from '../../components/States'

/** Card header used by every settings section. */
export function SectionCard({ title, description, actions, children, flush }: { title: string; description?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean }) {
  return (
    <section className={`card ${flush ? 'card-flush' : ''}`}>
      <div className="card-header settings-card-header">
        <div style={{ minWidth: 0 }}>
          <h2 className="card-title">{title}</h2>
          {description && <p className="settings-card-desc">{description}</p>}
        </div>
        {actions && <div className="row">{actions}</div>}
      </div>
      {children}
    </section>
  )
}

export function Forbidden() {
  return (
    <div className="card">
      <EmptyState icon={<ShieldOff />} title="没有访问权限" description="该页面仅管理员可见。如需访问，请联系管理员调整你的角色。" />
    </div>
  )
}

/** Truncated cell text with the full value as a tooltip. */
export function Clip({ text, max = 260, mono }: { text: string | null | undefined; max?: number; mono?: boolean }) {
  if (!text) return <span className="faint">—</span>
  return (
    <span className={`truncate ${mono ? 'mono' : ''}`} style={{ display: 'inline-block', maxWidth: max, verticalAlign: 'middle' }} title={text}>
      {text}
    </span>
  )
}

export function JsonDetails({ value, summary = '查看' }: { value: unknown; summary?: string }) {
  const empty = value === null || value === undefined || (typeof value === 'object' && Object.keys(value as object).length === 0)
  if (empty) return <span className="faint">—</span>
  const text = JSON.stringify(value, null, 2)
  return (
    <details className="json-details">
      <summary>{summary}</summary>
      <pre className="mono">{text}</pre>
    </details>
  )
}
