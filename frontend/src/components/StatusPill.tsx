import { CircleHelp, Clock, ExternalLink, Repeat } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Severity, Stage } from '../api/types'
import { formatDateTime, formatRelative } from '../lib/format'
import { componentStatusMeta, PROBE_STATE, SEVERITY, STAGE, type ProbeDisplayState, type Tone } from '../lib/status'

export function Pill({ tone, children, dot, title }: { tone: Tone; children: ReactNode; dot?: boolean; title?: string }) {
  return (
    <span className={`pill tone-${tone}`} title={title}>
      {dot && <span className="pill-dot" aria-hidden />}
      {children}
    </span>
  )
}

export function ProbeStatusPill({ state }: { state: ProbeDisplayState }) {
  const meta = PROBE_STATE[state]
  return (
    <Pill tone={meta.tone} dot={state !== 'unknown' && state !== 'paused'}>
      {state === 'unknown' && <CircleHelp aria-hidden />}
      {meta.label}
    </Pill>
  )
}

export function ProbeStatusDot({ state }: { state: ProbeDisplayState }) {
  const meta = PROBE_STATE[state]
  return <span className={`status-dot ${meta.dot}`} role="img" aria-label={meta.label} title={meta.label} />
}

export function ComponentStatusPill({ status }: { status: string }) {
  const meta = componentStatusMeta(status)
  const showDot = status !== 'unknown' && status !== 'unconfirmed'
  return (
    <Pill tone={meta.tone} dot={showDot}>
      {(status === 'unknown' || status === 'unconfirmed') && <CircleHelp aria-hidden />}
      {meta.label}
    </Pill>
  )
}

export function SeverityBadge({ severity }: { severity: Severity | undefined }) {
  const meta = SEVERITY[severity ?? 'Medium']
  return <Pill tone={meta.tone}>{meta.label}</Pill>
}

export function StagePill({ stage }: { stage: Stage | undefined }) {
  const meta = STAGE[stage ?? 'investigating']
  return (
    <Pill tone={meta.tone} dot>
      {meta.label}
    </Pill>
  )
}

/** Episode not yet confirmed by a human — internal only, amber outline. */
export function UnconfirmedBadge() {
  return (
    <Pill tone="unconfirmed" title="异常尚未经人工确认">
      <CircleHelp aria-hidden />
      未确认
    </Pill>
  )
}

/** Flapping marker; flapping never triggers alerts on its own. */
export function FlappingBadge() {
  return (
    <Pill tone="flapping" title="状态在短时间内反复变化，不触发告警">
      <Repeat aria-hidden />
      抖动
    </Pill>
  )
}

export function StaleBadge({ generatedAt, timeZone }: { generatedAt: string; timeZone?: string }) {
  return (
    <Pill tone="stale" title={formatDateTime(generatedAt, timeZone, true)}>
      <Clock aria-hidden />
      数据更新于 {formatRelative(generatedAt)}
    </Pill>
  )
}

/** External (third-party) probe: its failures are "not our fault". */
export function ExternalBadge({ compact }: { compact?: boolean }) {
  return (
    <Pill tone="maint" title="第三方依赖：故障不计入我方系统状态，状态页上显示为“非我方故障”">
      <ExternalLink aria-hidden />
      {compact ? '外部' : '外部依赖'}
    </Pill>
  )
}
