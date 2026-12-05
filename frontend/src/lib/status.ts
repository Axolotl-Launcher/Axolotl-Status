/**
 * Status semantics (docs/frontend-handoff.md §6). Every status shown in the UI
 * goes through these maps so the hard rules hold everywhere:
 * - `pending` reads "确认中", never as healthy
 * - `unknown` is grey + dashed, never operational
 * - `unconfirmed` is an amber outline, distinct from confirmed red
 */
import type { ComponentStatus, Probe, ProbeStatusName, Severity, Stage } from '../api/types'

export type Tone =
  | 'success'
  | 'warning'
  | 'orange'
  | 'danger'
  | 'info'
  | 'maint'
  | 'neutral'
  | 'unknown'
  | 'unconfirmed'
  | 'flapping'
  | 'stale'
  | 'brand'

/** Probe display state: the backend status plus the states the UI must surface on its own. */
export type ProbeDisplayState = ProbeStatusName | 'unknown' | 'paused' | 'archived'

export const PROBE_STATE: Record<ProbeDisplayState, { label: string; tone: Tone; dot: string }> = {
  up: { label: '正常', tone: 'success', dot: 'dot-up' },
  down: { label: '故障', tone: 'danger', dot: 'dot-down' },
  pending: { label: '确认中', tone: 'warning', dot: 'dot-pending' },
  maintenance: { label: '维护中', tone: 'maint', dot: 'dot-maintenance' },
  unknown: { label: '未知', tone: 'unknown', dot: 'dot-unknown' },
  paused: { label: '已暂停', tone: 'unknown', dot: 'dot-paused' },
  archived: { label: '已归档', tone: 'neutral', dot: 'dot-paused' },
}

export function probeDisplayState(probe: Pick<Probe, 'status' | 'paused' | 'archived_at' | 'runtime'>): ProbeDisplayState {
  if (probe.archived_at) return 'archived'
  if (probe.paused) return 'paused'
  // No heartbeat yet means there is no data: unknown, not whatever the default status is.
  if (!probe.runtime?.last_heartbeat_at) return 'unknown'
  return probe.status in PROBE_STATE ? probe.status : 'unknown'
}

export const COMPONENT_STATUS: Record<ComponentStatus, { label: string; tone: Tone; color: string }> = {
  operational: { label: '正常运行', tone: 'success', color: 'var(--success)' },
  degraded_performance: { label: '性能下降', tone: 'warning', color: 'var(--warning)' },
  partial_outage: { label: '部分中断', tone: 'orange', color: 'var(--orange)' },
  major_outage: { label: '严重中断', tone: 'danger', color: 'var(--danger)' },
  under_maintenance: { label: '维护中', tone: 'info', color: 'var(--info)' },
  unknown: { label: '未知', tone: 'unknown', color: 'var(--unknown)' },
  unconfirmed: { label: '待确认', tone: 'unconfirmed', color: 'var(--warning)' },
}

export function componentStatusMeta(status: string) {
  return COMPONENT_STATUS[status as ComponentStatus] ?? COMPONENT_STATUS.unknown
}

/** Statuses an editor may set manually or on an incident (no derived-only values). */
export const SETTABLE_COMPONENT_STATUSES = [
  'operational',
  'degraded_performance',
  'partial_outage',
  'major_outage',
  'under_maintenance',
] as const

export const OVERALL_HEADLINE: Record<ComponentStatus, string> = {
  operational: '所有系统运行正常',
  degraded_performance: '部分系统性能下降',
  partial_outage: '部分系统中断',
  major_outage: '系统严重中断',
  under_maintenance: '系统维护中',
  unknown: '当前状态未知',
  unconfirmed: '正在核实异常',
}

export const SEVERITY: Record<Severity, { label: string; tone: Tone }> = {
  Critical: { label: 'Critical', tone: 'danger' },
  High: { label: 'High', tone: 'orange' },
  Medium: { label: 'Medium', tone: 'warning' },
  Low: { label: 'Low', tone: 'neutral' },
}

export const SEVERITIES: Severity[] = ['Critical', 'High', 'Medium', 'Low']

export const STAGE: Record<Stage, { label: string; tone: Tone; color: string }> = {
  investigating: { label: '排查中', tone: 'danger', color: 'var(--danger)' },
  identified: { label: '已定位', tone: 'orange', color: 'var(--orange)' },
  monitoring: { label: '观察中', tone: 'info', color: 'var(--info)' },
  resolved: { label: '已解决', tone: 'success', color: 'var(--success)' },
}

export const STAGES: Stage[] = ['investigating', 'identified', 'monitoring', 'resolved']

export const ERROR_CLASS: Record<string, string> = {
  timeout: '超时',
  dns: 'DNS',
  tls: 'TLS',
  tcp: 'TCP',
  http_status: 'HTTP 状态码',
  assertion: '断言失败',
  script_exception: '脚本异常',
  resource_exceeded: '资源超限',
  config: '配置错误',
  node_unreachable: '节点不可达',
  none: '—',
}

export function errorClassLabel(value: string | null | undefined): string {
  if (!value) return '—'
  return ERROR_CLASS[value] ?? value
}

export const PROBE_TYPE_LABEL: Record<string, string> = {
  http: 'HTTP',
  keyword: '关键字',
  json_query: 'JSON 查询',
  port: 'TCP 端口',
  ping: 'Ping',
  dns: 'DNS',
  tls: 'TLS 证书',
  push: 'Push',
  postgres: 'PostgreSQL',
  mysql: 'MySQL',
  redis: 'Redis',
  python: 'Python 脚本',
  manual: '手动',
  group: '分组',
}

export const ROLE_LABEL: Record<string, string> = {
  admin: '管理员',
  editor: '编辑者',
  viewer: '只读',
}

/** Uptime bar tone for a daily availability value. */
export function barClass(value: number | null): string {
  if (value === null) return 'bar-none'
  if (value >= 0.999) return ''
  if (value >= 0.99) return 'bar-minor'
  return 'bar-major'
}
