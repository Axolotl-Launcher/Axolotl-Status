import type { Tag } from '../../api/types'

export function formatInterval(seconds: number | undefined): string {
  if (!seconds) return '—'
  if (seconds < 60) return `${seconds}s`
  if (seconds % 3600 === 0) return `${seconds / 3600}h`
  if (seconds % 60 === 0) return `${seconds / 60}m`
  return `${seconds}s`
}

export function TagList({ tags }: { tags: Tag[] | undefined }) {
  if (!tags?.length) return null
  return (
    <>
      {tags.map((tag) => (
        <span key={tag.id} className="tag-chip">
          <i style={{ background: tag.color || 'var(--text-muted)' }} />
          {tag.name}
        </span>
      ))}
    </>
  )
}

/** Domain expiry countdown: amber under 30 days, red under 7. */
export function DomainExpiry({ days }: { days: number | null | undefined }) {
  if (days === null || days === undefined) return <span className="faint">—</span>
  const tone = days < 7 ? 'danger' : days < 30 ? 'warning' : null
  if (!tone) return <span className="field-hint tabular">{days} 天</span>
  return <span className={`pill tone-${tone} tabular`}>{days < 0 ? `已过期 ${-days} 天` : `${days} 天`}</span>
}

/** The single most identifying option of a probe (URL, host:port…), for summaries. */
export function probeTarget(type: string, options: Record<string, unknown>): string | null {
  const str = (key: string) => (options[key] === undefined || options[key] === null || options[key] === '' ? null : String(options[key]))
  switch (type) {
    case 'http':
    case 'keyword':
    case 'json_query':
      return str('url')
    case 'port':
    case 'postgres':
    case 'mysql':
    case 'redis':
      return str('hostname') ? `${str('hostname')}${str('port') ? `:${str('port')}` : ''}` : null
    case 'tls':
      return str('hostname') ? `${str('hostname')}:${str('port') ?? 443}` : null
    case 'ping':
    case 'dns':
      return str('hostname')
    default:
      return null
  }
}
