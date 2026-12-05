import { CalendarClock, CircleHelp, ExternalLink, WifiOff } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import type { ComponentStatus, ExternalDependency, PageSnapshot, SnapshotComponent, SnapshotIncident, SnapshotMaintenance, UptimeBar } from '../../api/types'
import { useNow } from '../../components/TimeAgo'
import { formatDateTime, formatRelative, parseDate } from '../../lib/format'
import { componentStatusMeta, OVERALL_HEADLINE, STAGE } from '../../lib/status'
import { BrandLogo, PoweredBy } from '../../components/BrandLogo'

/**
 * Staleness is computed client-side: when nginx serves the snapshot file
 * directly the payload always says `stale: false`.
 */
export function isSnapshotStale(snapshot: PageSnapshot, now = Date.now()): boolean {
  if (snapshot.stale) return true
  const generated = parseDate(snapshot.generated_at)
  if (!generated) return true
  const limitMs = (snapshot.stale_after_seconds || 120) * 1000
  return now - generated.getTime() > limitMs
}

/** Visual tone of a public status: drives icon, banner and text colour. */
type PubTone = 'ok' | 'warn' | 'partial' | 'down' | 'maint' | 'unknown'

const TONE: Record<ComponentStatus, PubTone> = {
  operational: 'ok',
  degraded_performance: 'warn',
  unconfirmed: 'warn',
  partial_outage: 'partial',
  major_outage: 'down',
  under_maintenance: 'maint',
  unknown: 'unknown',
}

/** Filled status glyph: circle with a white mark, dashed outline for unknown. */
function StatusGlyph({ status, size = 16 }: { status: ComponentStatus; size?: number }) {
  const tone = TONE[status] ?? 'unknown'
  if (tone === 'unknown') {
    return (
      <svg className="pub-glyph pt-unknown" width={size} height={size} viewBox="0 0 16 16" aria-hidden>
        <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="2.4 2" />
        <path d="M6.3 6.2a1.8 1.8 0 1 1 2.6 1.6c-.6.3-.9.7-.9 1.3M8 11.2v.1" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
      </svg>
    )
  }
  const mark =
    tone === 'ok' ? (
      <path d="m4.8 8.2 2.1 2.1 4.3-4.5" />
    ) : tone === 'down' ? (
      <path d="m5.6 5.6 4.8 4.8m0-4.8-4.8 4.8" />
    ) : tone === 'maint' ? (
      <path d="M8 4.8v3.4l2.2 1.4" />
    ) : (
      <path d="M8 4.6v4M8 11.2v.1" />
    )
  return (
    <svg className={`pub-glyph pt-${tone}`} width={size} height={size} viewBox="0 0 16 16" aria-hidden>
      <circle cx="8" cy="8" r="8" fill="currentColor" />
      <g fill="none" stroke="#fff" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        {mark}
      </g>
    </svg>
  )
}

function PageTime({ value, timeZone, seconds }: { value: string | null | undefined; timeZone: string; seconds?: boolean }) {
  if (!value) return <span>—</span>
  return (
    <time dateTime={value} className="nowrap">
      {formatDateTime(value, timeZone || undefined, seconds)}
    </time>
  )
}

interface StatusPageViewProps {
  snapshot: PageSnapshot
  /** Right side of the header (public page: subscribe button). */
  headerAction?: ReactNode
  /** Extra notice above the status banner (e.g. refresh failures). */
  notice?: ReactNode
}

/** Shared renderer for the public status page and the internal preview. */
export function StatusPageView({ snapshot, headerAction, notice }: StatusPageViewProps) {
  const now = useNow()
  const tz = snapshot.page.timezone || 'UTC'
  const stale = isSnapshotStale(snapshot, now)
  const active = snapshot.incidents.filter((incident) => !incident.resolved_at)
  const past = snapshot.incidents.filter((incident) => incident.resolved_at)
  const external = snapshot.external_dependencies ?? []
  const externalDown = external.filter((dep) => dep.status === 'major_outage')

  return (
    <div className="pub">
      <header className="pub-header">
        <div className="pub-brand">
          <BrandLogo size={26} className="pub-logo" />
          <h1 className="pub-name">{snapshot.page.name}</h1>
        </div>
        {headerAction}
      </header>

      {notice}

      {stale && (
        <div className="pub-notice" role="status">
          <CircleHelp aria-hidden />
          <span>
            状态数据可能不是最新的，数据更新于 <PageTime value={snapshot.generated_at} timeZone={tz} seconds />（{tz}，{formatRelative(snapshot.generated_at, now)}）。
          </span>
        </div>
      )}

      {snapshot.node.status === 'down' && (
        <div className="pub-notice" role="status">
          <WifiOff aria-hidden />
          <span>监测节点暂时不可用，状态可能不是最新。</span>
        </div>
      )}

      <OverallBanner snapshot={snapshot} activeCount={active.length} externalDown={externalDown} />

      {active.map((incident) => (
        <IncidentCard key={incident.id} incident={incident} timeZone={tz} />
      ))}

      {snapshot.maintenances.length > 0 && (
        <section className="pub-card">
          <div className="pub-card-head">
            <h2 className="pub-card-title">计划维护</h2>
          </div>
          {snapshot.maintenances.map((item) => (
            <MaintenanceRow key={item.id} item={item} timeZone={tz} />
          ))}
        </section>
      )}

      <section className="pub-card">
        <div className="pub-card-head">
          <h2 className="pub-card-title">系统状态</h2>
          <BarRange components={snapshot.components} timeZone={tz} />
        </div>
        {snapshot.components.length === 0 ? (
          <div className="pub-row pub-row-empty">
            <StatusGlyph status="unknown" />
            此状态页尚未配置任何组件，当前状态未知。
          </div>
        ) : (
          <ComponentList components={snapshot.components} timeZone={tz} />
        )}
      </section>

      {external.length > 0 && <ExternalCard dependencies={external} timeZone={tz} />}

      {past.length > 0 && (
        <section className="pub-card">
          <div className="pub-card-head">
            <h2 className="pub-card-title">近期事故</h2>
            <span className="pub-card-sub">过去 14 天</span>
          </div>
          {past.map((incident) => (
            <PastIncidentRow key={incident.id} incident={incident} timeZone={tz} />
          ))}
        </section>
      )}

      <footer className="pub-footer">
        {snapshot.page.footer_text && <p>{snapshot.page.footer_text}</p>}
        <p>时区：{tz}</p>
        <PoweredBy />
      </footer>
    </div>
  )
}

function OverallBanner({ snapshot, activeCount, externalDown }: { snapshot: PageSnapshot; activeCount: number; externalDown: ExternalDependency[] }) {
  const status = snapshot.overall_status
  const tone = TONE[status] ?? 'unknown'
  let body: ReactNode
  if (tone === 'unknown') body = '监测数据不足，暂时无法确认系统状态。这不代表服务正常或异常。'
  else if (tone === 'maint') body = '部分系统正在进行计划维护，详情见下方。'
  else if (tone !== 'ok') body = activeCount > 0 ? '我们正在处理影响部分系统的问题，详情见下方事故更新。' : '部分系统运行异常，我们正在排查。'
  else body = '目前没有已知问题影响我们的系统。'

  return (
    <section className={`pub-banner pt-${tone}`} aria-live="polite">
      <div className="pub-banner-head">
        <StatusGlyph status={status} size={18} />
        <h2 className="pub-banner-title">{OVERALL_HEADLINE[status] ?? OVERALL_HEADLINE.unknown}</h2>
      </div>
      <div className="pub-banner-body">
        <p>{body}</p>
        {externalDown.length > 0 && (
          <p className="pub-banner-external">
            <ExternalLink aria-hidden />
            <span>{externalDown.map((dep) => dep.name).join('、')} 出现异常，可能影响部分功能。</span>
          </p>
        )}
      </div>
    </section>
  )
}

function BarRange({ components, timeZone }: { components: SnapshotComponent[]; timeZone: string }) {
  const bars = components.find((component) => component.daily_bars.length > 0)?.daily_bars
  if (!bars) return null
  const month = (date: string) => new Intl.DateTimeFormat('zh-CN', { timeZone, year: 'numeric', month: 'long' }).format(new Date(`${date}T12:00:00Z`))
  return (
    <span className="pub-card-sub">
      {month(bars[0].date)} – {month(bars[bars.length - 1].date)}
    </span>
  )
}

function ComponentList({ components, timeZone }: { components: SnapshotComponent[]; timeZone: string }) {
  // Preserve snapshot order; components sharing a group render under one heading.
  const groups: Array<{ name: string | null; items: SnapshotComponent[] }> = []
  for (const component of components) {
    const last = groups[groups.length - 1]
    if (last && last.name === component.group) last.items.push(component)
    else groups.push({ name: component.group, items: [component] })
  }
  return (
    <>
      {groups.map((group, index) => (
        <div key={`${group.name ?? 'none'}-${index}`}>
          {group.name && <div className="pub-group">{group.name}</div>}
          {group.items.map((component) => (
            <ComponentRow key={component.id} component={component} timeZone={timeZone} />
          ))}
        </div>
      ))}
    </>
  )
}

function ComponentRow({ component, timeZone }: { component: SnapshotComponent; timeZone: string }) {
  const meta = componentStatusMeta(component.status)
  const tone = TONE[component.status] ?? 'unknown'
  const uptime = component.uptime_90d?.value == null ? '—' : component.uptime_90d.display
  return (
    <div className="pub-row">
      <div className="pub-row-head">
        <StatusGlyph status={component.status} />
        <h3 className="pub-row-name">{component.name}</h3>
        {tone !== 'ok' && <span className={`pub-row-status pt-${tone}`}>{meta.label}</span>}
        {component.show_uptime && uptime !== '—' && <span className="pub-row-uptime">{uptime} 可用</span>}
      </div>
      {component.external_issue && (
        <p className="pub-row-note">
          <ExternalLink aria-hidden />
          受第三方服务异常影响
        </p>
      )}
      {component.show_uptime && component.daily_bars.length > 0 && <DailyBars bars={component.daily_bars} timeZone={timeZone} />}
    </div>
  )
}

function barTone(bar: UptimeBar): string {
  const value = bar.availability.value
  if (value === null) return 'none'
  if (value < 0.99) return 'down'
  if (value < 0.999 || bar.incidents > 0) return 'warn'
  return 'ok'
}

/** 90 daily bars with a hover card, like incident.io's uptime strip. */
function DailyBars({ bars, timeZone }: { bars: UptimeBar[]; timeZone: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const current = hover === null ? null : bars[hover]
  const date = (value: string) => new Intl.DateTimeFormat('zh-CN', { timeZone, year: 'numeric', month: 'long', day: 'numeric', weekday: 'short' }).format(new Date(`${value}T12:00:00Z`))
  // Keep the card inside the strip: anchor left/right edges near the ends.
  const ratio = hover === null ? 0 : (hover + 0.5) / bars.length
  const position = ratio < 0.2 ? { left: `${ratio * 100}%`, transform: 'translateX(-12px)' } : ratio > 0.8 ? { left: `${ratio * 100}%`, transform: 'translateX(calc(-100% + 12px))' } : { left: `${ratio * 100}%`, transform: 'translateX(-50%)' }

  return (
    <div className="pub-bars-wrap" onMouseLeave={() => setHover(null)}>
      <div className="pub-bars" role="list" aria-label={`最近 ${bars.length} 天可用率`}>
        {bars.map((bar, index) => {
          const label = `${date(bar.date)}：${bar.availability.value === null ? '暂无数据' : `可用率 ${bar.availability.display}`}${bar.incidents ? '，有公开事故' : ''}`
          return <span key={bar.date} role="listitem" aria-label={label} className={`pub-bar bar-${barTone(bar)}`} onMouseEnter={() => setHover(index)} />
        })}
      </div>
      {current && (
        <div className="pub-bar-card" style={position} role="tooltip">
          <div className="pub-bar-card-date">{date(current.date)}</div>
          {current.availability.value === null ? (
            <div className="pub-bar-card-line">
              <StatusGlyph status="unknown" size={14} />
              暂无数据
            </div>
          ) : (
            <>
              <div className="pub-bar-card-line">
                <StatusGlyph status={current.incidents ? 'degraded_performance' : barTone(current) === 'ok' ? 'operational' : barTone(current) === 'down' ? 'major_outage' : 'degraded_performance'} size={14} />
                {current.incidents ? '当天有公开事故' : barTone(current) === 'ok' ? '无事故' : '部分时段不可用'}
              </div>
              <div className="pub-bar-card-meta">可用率 {current.availability.display}</div>
            </>
          )}
        </div>
      )}
    </div>
  )
}

function ExternalCard({ dependencies, timeZone }: { dependencies: ExternalDependency[]; timeZone: string }) {
  return (
    <section className="pub-card">
      <div className="pub-card-head">
        <h2 className="pub-card-title">外部依赖</h2>
      </div>
      {dependencies.map((dep) => {
        const tone = TONE[dep.status] ?? 'unknown'
        const label = tone === 'down' ? '中断' : componentStatusMeta(dep.status).label
        const bars = dep.show_uptime ? (dep.daily_bars ?? []) : []
        const uptime = dep.show_uptime && dep.uptime_90d?.value != null ? dep.uptime_90d.display : null
        return (
          <div key={`${dep.kind ?? 'probe'}-${dep.id}`} className="pub-row">
            <div className="pub-row-head">
              <StatusGlyph status={dep.status} />
              <h3 className="pub-row-name">{dep.name}</h3>
              <span className="pub-row-end">
                {uptime && <span className="pub-row-uptime">{uptime} 可用</span>}
                {tone === 'down' && <span className="pub-nof">非我方故障</span>}
                <span className={`pub-row-status pt-${tone}`}>{label}</span>
              </span>
            </div>
            {tone === 'down' && (
              <p className="pub-row-note">
                {dep.since ? (
                  <>
                    自 <PageTime value={dep.since} timeZone={timeZone} /> 起异常
                  </>
                ) : (
                  '服务异常'
                )}
                {dep.components.length > 0 && <> · 可能影响：{dep.components.join('、')}</>}
              </p>
            )}
            {bars.length > 0 && <DailyBars bars={bars} timeZone={timeZone} />}
          </div>
        )
      })}
    </section>
  )
}

function stageTone(stage: string): PubTone {
  switch (stage) {
    case 'investigating':
      return 'down'
    case 'identified':
      return 'partial'
    case 'monitoring':
      return 'maint'
    default:
      return 'ok'
  }
}

function IncidentCard({ incident, timeZone }: { incident: SnapshotIncident; timeZone: string }) {
  const updates = [...incident.updates].sort((a, b) => b.created_at.localeCompare(a.created_at))
  const tone = stageTone(incident.stage)
  return (
    <article className={`pub-incident pt-${tone}`}>
      <div className="pub-incident-head">
        <h2 className="pub-incident-title">{incident.title}</h2>
        <span className={`pub-stage pt-${tone}`}>{STAGE[incident.stage]?.label ?? incident.stage}</span>
      </div>
      <p className="pub-incident-meta">
        开始于 <PageTime value={incident.started_at} timeZone={timeZone} />
        {incident.components.length > 0 && <> · 影响 {incident.components.map((c) => c.name).join('、')}</>}
      </p>
      {updates.length > 0 && (
        <ol className="pub-updates">
          {updates.map((update, index) => (
            <li key={`${update.created_at}-${index}`} className="pub-update">
              <div className="pub-update-head">
                <span className={`pub-stage-text pt-${stageTone(update.stage)}`}>{STAGE[update.stage]?.label ?? update.stage}</span>
                <PageTime value={update.created_at} timeZone={timeZone} />
              </div>
              <p className="pub-update-body">{update.message}</p>
            </li>
          ))}
        </ol>
      )}
    </article>
  )
}

function PastIncidentRow({ incident, timeZone }: { incident: SnapshotIncident; timeZone: string }) {
  const latest = [...incident.updates].sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
  return (
    <div className="pub-row">
      <div className="pub-row-head">
        <StatusGlyph status="operational" />
        <h3 className="pub-row-name">{incident.title}</h3>
        <span className="pub-row-uptime">
          <PageTime value={incident.resolved_at} timeZone={timeZone} /> 已解决
        </span>
      </div>
      {latest && <p className="pub-row-note pub-clamp">{latest.message}</p>}
    </div>
  )
}

function MaintenanceRow({ item, timeZone }: { item: SnapshotMaintenance; timeZone: string }) {
  const running = item.status === 'in_progress'
  return (
    <div className="pub-row">
      <div className="pub-row-head">
        <CalendarClock className={`pub-glyph-icon ${running ? 'pt-maint' : ''}`} aria-hidden />
        <h3 className="pub-row-name">{item.title}</h3>
        <span className={`pub-row-status ${running ? 'pt-maint' : 'pt-muted'}`}>{running ? '进行中' : '已计划'}</span>
      </div>
      <p className="pub-row-note">
        <PageTime value={item.scheduled_from} timeZone={timeZone} />
        {item.scheduled_to ? (
          <>
            {' '}
            – <PageTime value={item.scheduled_to} timeZone={timeZone} />
          </>
        ) : (
          ' 起，结束时间待定'
        )}
      </p>
    </div>
  )
}
