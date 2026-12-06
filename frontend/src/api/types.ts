/**
 * Domain types. Generated schema types are re-exported where the OpenAPI
 * contract is precise; responses the contract leaves as free-form objects are
 * typed here from the backend implementation.
 */
import type { components } from './schema'

type S = components['schemas']

export type User = S['User'] & {
  github_login?: string
  has_usable_password?: boolean
}
export type APIToken = S['APIToken']
export type APITokenIssued = S['APITokenIssued']
export type Tag = S['Tag']
export type EpisodeBrief = S['EpisodeBrief']
export type Episode = S['Episode']
export type Heartbeat = S['Heartbeat']
export type HeartbeatPage = S['HeartbeatPage']
export type ProbeType = S['ProbeTypeEnum']
export type ProbeRequest = S['ProbeRequest']
export type ProbeSecret = S['ProbeSecret']
export type ScriptVersion = S['ScriptVersion']
export type PushTokenRotated = S['PushTokenRotated']
export type Severity = S['SeverityEnum']
export type Stage = S['StageEnum']
export type IncidentUpdate = S['IncidentUpdate']
export type IncidentTask = S['IncidentTask']
export type IncidentRoleName = S['IncidentRoleWriteRoleEnum']
export type Maintenance = S['Maintenance']
export type MaintenanceStrategy = S['StrategyEnum']
export type StatusPage = S['Page']
export type Visibility = S['VisibilityEnum']
export type Subscriber = S['Subscriber']
export type ComponentStatusHistory = S['ComponentStatusHistory']
export type PublicComponentStatus = S['Status21aEnum']
export type AdminUser = S['AdminUser']
export type Role = S['Role43bEnum']
export type AuditLog = S['AuditLog']
export type Channel = S['Channel']
export type ChannelProbe = S['ChannelProbe']
export type CleanupLog = S['CleanupLog']
export type RetentionConfig = S['RetentionConfig']
export type Outbox = S['Outbox']
export type AutoEscalationRule = S['AutoEscalationRule']

export type SmtpSecurity = 'starttls' | 'ssl' | 'none'

export interface SmtpConfig {
  enabled: boolean
  host: string
  port: number
  username: string
  has_password: boolean
  security: SmtpSecurity
  from_email: string
  timeout: number
  updated_at: string
  default_from_email: string
  env_host: string
}

/** Page-number pagination as implemented by `StandardPagination`. */
export interface Paginated<T> {
  results: T[]
  page: number
  page_size: number
  total: number
}

export type ProbeStatusName = 'up' | 'down' | 'pending' | 'maintenance'

export type ComponentStatus =
  | 'operational'
  | 'under_maintenance'
  | 'degraded_performance'
  | 'partial_outage'
  | 'major_outage'
  | 'unconfirmed'
  | 'unknown'

/** Availability values always carry a pre-formatted `display`; never re-round. */
export interface AvailabilityValue {
  value: number | null
  display: string
}

export interface ProbeRuntime {
  retries: number
  confirmation_count: number
  recovery_count: number
  first_failed_at: string | null
  first_recovered_at: string | null
  last_heartbeat_at: string | null
  last_run_at: string | null
  last_status_change_at: string | null
  skipped_runs_total: number
  last_skipped_at: string | null
  last_skip_reason: string
}

export interface Assertion {
  source: string
  operator: string
  expected: string
  severity: 'fatal' | 'observe'
}

export type Probe = Omit<S['Probe'], 'status' | 'runtime' | 'availability' | 'open_episode' | 'options' | 'assertions'> & {
  status: ProbeStatusName
  runtime: ProbeRuntime
  availability: (AvailabilityValue & { window: string }) | null
  open_episode: EpisodeBrief | null
  options: Record<string, unknown>
  assertions: Assertion[]
}

export interface StatusBarFailure {
  probe_id: number
  name: string
  status: ProbeStatusName
  error_class: string
  since: string | null
  episode_id: number | null
  unconfirmed: boolean
  flapping: boolean
  external: boolean
}

export interface NodeStatus {
  status: 'healthy' | 'down'
  last_seen_at: string | null
  running_count: number
  queue_depth: number
  python_running: number
  skipped_total: number
  clock_skew_ms: number
}

export interface StatusBar {
  generated_at: string
  stale: boolean
  /** Our own failing probes; external (third-party) failures are counted separately. */
  failing_probes: number
  external_failing_probes: number
  pending_probes: number
  unconfirmed_episodes: number
  open_incidents: number
  flapping_episodes: number
  blind_probes: number
  maintenance_probes: number
  node: NodeStatus
  top_failures: StatusBarFailure[]
}

export interface Health {
  status: 'ok' | 'degraded'
  database: boolean
  worker: { healthy: boolean; last_seen_at: string | null }
  generated_at: string
}

export type AvailabilityWindow = '24h' | '7d' | '30d' | '90d' | '1y'

export interface ProbeAvailability {
  window: AvailabilityWindow
  from: string
  to: string
  episode_duration: AvailabilityValue & { window_seconds?: number; down_seconds?: number; blind_seconds?: number }
  heartbeat_count: AvailabilityValue & { up?: number; down?: number; pending?: number; maintenance?: number }
}

export interface LatencyBucket {
  bucket: string
  min: number | null
  avg: number | null
  max: number | null
  p95: number | null
  total: number
}

export interface LatencySeries {
  granularity: 'minute' | 'hour' | 'day'
  from: string
  to: string
  buckets: LatencyBucket[]
}

export interface Certificates {
  certificates: Array<{
    subject: string | null
    issuer: string | null
    not_after: string | null
    days_left: number | null
    checked_at: string
  }>
  domain: {
    domain: string
    expires_at: string | null
    days_left: number | null
    checked_at: string | null
    error: string
  } | null
}

export interface Artifact {
  id: number
  path: string
  sha256: string
  size: number
  content_type: string
  kind: string
  created_at: string
  expires_at: string | null
}

export interface TestRun {
  request_id: number
  status: string
  result?: unknown
  finished_at?: string | null
}

export interface ScriptDiff {
  from: number
  to: number
  diff: string
}

export interface IncidentComponentLink {
  component_id: number
  name: string
  status: PublicComponentStatus
}

export type Incident = Omit<S['Incident'], 'components'> & { components: IncidentComponentLink[] }

export interface IncidentRole {
  user_id: number
  role: IncidentRoleName
}

export interface StatusComponent extends Omit<S['Component'], 'status'> {
  status: ComponentStatus
}

export interface UptimeBar {
  date: string
  availability: AvailabilityValue
  incidents: number
}

export interface ComponentUptime {
  component: number
  days: number
  bars: UptimeBar[]
}

export interface ActiveMaintenances {
  generated_at: string
  maintenances: Array<{
    id: number
    name: string
    strategy: MaintenanceStrategy
    start_at: string | null
    end_at: string | null
    probes: number[]
  }>
}

export interface WorkerRow {
  node: string
  last_seen_at: string
  healthy: boolean
  version: string
  running_count: number
  queue_depth: number
  python_running: number
  skipped_total: number
  clock_skew_ms: number
}

/* ---------- Public status page snapshot ---------- */

export interface SnapshotComponent {
  id: number
  name: string
  group: string | null
  status: ComponentStatus
  pending_anomaly: boolean
  show_uptime: boolean
  uptime_90d: AvailabilityValue | null
  daily_bars: UptimeBar[]
  unknown_reason?: string
  /** A linked external dependency is down; the component itself stays operational. */
  external_issue?: boolean
}

/**
 * Third-party dependency: shown separately, never degrades overall status.
 * Failures show as an outage immediately (no confirmation) and never become incidents.
 * `kind: 'component'` is a component made only of external probes (it is not listed
 * under components); `kind: 'probe'` is an external probe inside a mixed component.
 * `components` lists the *other* components it may affect.
 */
export interface ExternalDependency {
  kind?: 'component' | 'probe'
  id: number
  name: string
  status: ComponentStatus
  not_our_fault: true
  since: string | null
  components: string[]
  /** Uptime of the dependency itself (kind=component with show_uptime). */
  show_uptime?: boolean
  uptime_90d?: AvailabilityValue | null
  daily_bars?: UptimeBar[]
}

export interface SnapshotIncident {
  id: number
  title: string
  severity: Severity
  stage: Stage
  started_at: string
  resolved_at: string | null
  components: Array<{ id: number; name: string; status: PublicComponentStatus }>
  updates: Array<{ stage: Stage; message: string; created_at: string }>
}

export interface SnapshotMaintenance {
  id: number
  title: string
  status: 'in_progress' | 'scheduled'
  scheduled_from: string
  scheduled_to: string | null
}

export interface PageSnapshot {
  /** allow_subscriptions is absent in snapshots generated before the setting existed. */
  page: { slug: string; name: string; description: string; timezone: string; footer_text: string; allow_subscriptions?: boolean }
  revision: number
  generated_at: string
  stale_after_seconds: number
  stale: boolean
  overall_status: ComponentStatus
  node: { status: 'healthy' | 'down'; last_seen_at: string | null }
  components: SnapshotComponent[]
  /** Absent in snapshots generated before the external flag existed. */
  external_dependencies?: ExternalDependency[]
  incidents: SnapshotIncident[]
  maintenances: SnapshotMaintenance[]
}
