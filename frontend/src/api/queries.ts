/**
 * Query keys and fetchers, grouped by domain. Components call `useQuery` with
 * these so keys stay consistent for invalidation.
 */
import { api } from './client'
import type {
  ActiveMaintenances,
  AdminUser,
  APIToken,
  Artifact,
  AuditLog,
  AutoEscalationRule,
  Certificates,
  Channel,
  ChannelProbe,
  CleanupLog,
  ComponentStatusHistory,
  ComponentUptime,
  Episode,
  Health,
  HeartbeatPage,
  Incident,
  IncidentRole,
  IncidentTask,
  IncidentUpdate,
  LatencySeries,
  Maintenance,
  Outbox,
  PageSnapshot,
  Paginated,
  Probe,
  ProbeAvailability,
  ProbeSecret,
  RetentionConfig,
  ScriptDiff,
  ScriptVersion,
  SmtpConfig,
  StatusBar,
  StatusComponent,
  StatusPage,
  Subscriber,
  Tag,
  WorkerRow,
} from './types'

type Params = Record<string, string | number | boolean | undefined | null>
type Opts = { signal?: AbortSignal }

export const keys = {
  statusBar: ['status-bar'] as const,
  health: ['health'] as const,
  tags: ['tags'] as const,
  probes: ['probes'] as const,
  probeList: (params: Params) => ['probes', 'list', params] as const,
  probe: (id: number) => ['probes', id] as const,
  probeSub: (id: number, sub: string, params?: Params) => ['probes', id, sub, params ?? {}] as const,
  episodes: ['episodes'] as const,
  episodeList: (params: Params) => ['episodes', 'list', params] as const,
  incidents: ['incidents'] as const,
  incidentList: (params: Params) => ['incidents', 'list', params] as const,
  incident: (id: number) => ['incidents', id] as const,
  incidentSub: (id: number, sub: string) => ['incidents', id, sub] as const,
  maintenances: ['maintenances'] as const,
  statusPages: ['status-pages'] as const,
  statusPage: (id: number) => ['status-pages', id] as const,
  statusPageSub: (id: number, sub: string) => ['status-pages', id, sub] as const,
  components: ['components'] as const,
  componentList: (pageId: number) => ['components', 'list', pageId] as const,
  componentSub: (id: number, sub: string) => ['components', id, sub] as const,
  tokens: ['auth', 'tokens'] as const,
  admin: (sub: string, params?: Params) => ['admin', sub, params ?? {}] as const,
  publicPage: (slug: string) => ['public', slug] as const,
}

/** Fetch every page of a small configuration list (tags, components, users…). */
export async function fetchAll<T>(path: string, params: Params = {}, opts: Opts = {}): Promise<T[]> {
  const out: T[] = []
  for (let page = 1; page < 50; page++) {
    const data = await api<Paginated<T>>(path, { query: { ...params, page, page_size: 200 }, signal: opts.signal })
    out.push(...data.results)
    if (out.length >= data.total || data.results.length === 0) break
  }
  return out
}

function probeRead<T>(id: number, sub: string, query: Params, o: Opts): Promise<T> {
  return api<T>(`/api/v1/probes/${id}${sub}`, { query: { ...query, include_archived: true }, signal: o.signal })
}

export const fetchers = {
  statusBar: (o: Opts) => api<StatusBar>('/api/v1/status-bar', o),
  health: (o: Opts) => api<Health>('/api/v1/health', o),
  tags: (o: Opts) => fetchAll<Tag>('/api/v1/tags', {}, o),

  probes: (params: Params, o: Opts) => api<Paginated<Probe>>('/api/v1/probes', { query: params, signal: o.signal }),
  allProbes: (o: Opts) => fetchAll<Probe>('/api/v1/probes', { ordering: 'name' }, o),
  // The probe viewset hides archived probes unless include_archived=true, and the
  // filter also applies to detail and nested routes; pass it so archived probes stay viewable.
  probe: (id: number, o: Opts) => probeRead<Probe>(id, '', {}, o),
  heartbeats: (id: number, params: Params, o: Opts) => probeRead<HeartbeatPage>(id, '/heartbeats', params, o),
  availability: (id: number, window: string, o: Opts) => probeRead<ProbeAvailability>(id, '/availability', { window }, o),
  latency: (id: number, params: Params, o: Opts) => probeRead<LatencySeries>(id, '/latency', params, o),
  certificates: (id: number, o: Opts) => probeRead<Certificates>(id, '/certificates', {}, o),
  artifacts: (id: number, o: Opts) => probeRead<Artifact[]>(id, '/artifacts', {}, o),
  secrets: (id: number, o: Opts) => probeRead<ProbeSecret[]>(id, '/secrets', {}, o),
  scriptVersions: (id: number, o: Opts) => probeRead<ScriptVersion[]>(id, '/script-versions', {}, o),
  scriptDiff: (id: number, from: number, to: number, o: Opts) => probeRead<ScriptDiff>(id, '/script-versions/diff', { from, to }, o),

  episodes: (params: Params, o: Opts) => api<Paginated<Episode>>('/api/v1/episodes', { query: params, signal: o.signal }),

  incidents: (params: Params, o: Opts) => api<Paginated<Incident>>('/api/v1/incidents', { query: params, signal: o.signal }),
  incident: (id: number, o: Opts) => api<Incident>(`/api/v1/incidents/${id}`, o),
  incidentUpdates: (id: number, o: Opts) => api<IncidentUpdate[]>(`/api/v1/incidents/${id}/updates`, o),
  incidentTasks: (id: number, o: Opts) => api<IncidentTask[]>(`/api/v1/incidents/${id}/tasks`, o),
  incidentRoles: (id: number, o: Opts) => api<IncidentRole[]>(`/api/v1/incidents/${id}/roles`, o),

  maintenances: (o: Opts) => fetchAll<Maintenance>('/api/v1/maintenances', {}, o),
  activeMaintenances: (o: Opts) => api<ActiveMaintenances>('/api/v1/maintenances/active', o),

  statusPages: (o: Opts) => fetchAll<StatusPage>('/api/v1/status-pages', {}, o),
  statusPage: (id: number, o: Opts) => api<StatusPage>(`/api/v1/status-pages/${id}`, o),
  pageSnapshot: (id: number, o: Opts) => api<PageSnapshot>(`/api/v1/status-pages/${id}/snapshot`, o),
  pageAcl: (id: number, o: Opts) => api<{ user_ids: number[] }>(`/api/v1/status-pages/${id}/acl`, o),
  pageSubscribers: (id: number, o: Opts) => api<Subscriber[]>(`/api/v1/status-pages/${id}/subscribers`, o),
  components: (pageId: number, o: Opts) => fetchAll<StatusComponent>('/api/v1/components', { page: pageId }, o),
  allComponents: (o: Opts) => fetchAll<StatusComponent>('/api/v1/components', {}, o),
  componentHistory: (id: number, o: Opts) => api<ComponentStatusHistory[]>(`/api/v1/components/${id}/history`, o),
  componentUptime: (id: number, o: Opts) => api<ComponentUptime>(`/api/v1/components/${id}/uptime`, { query: { days: 90 }, signal: o.signal }),

  tokens: (o: Opts) => fetchAll<APIToken>('/api/v1/auth/tokens', {}, o),

  settings: (o: Opts) => api<RetentionConfig>('/api/v1/admin/settings', o),
  smtp: (o: Opts) => api<SmtpConfig>('/api/v1/admin/smtp', o),
  cleanupLogs: (o: Opts) => api<CleanupLog[]>('/api/v1/admin/cleanup/logs', o),
  worker: (o: Opts) => api<{ generated_at: string; workers: WorkerRow[] }>('/api/v1/admin/worker', o),
  users: (o: Opts) => fetchAll<AdminUser>('/api/v1/admin/users', {}, o),
  auditLogs: (params: Params, o: Opts) => api<Paginated<AuditLog>>('/api/v1/admin/audit-logs', { query: params, signal: o.signal }),
  channels: (o: Opts) => fetchAll<Channel>('/api/v1/admin/notification-channels', {}, o),
  channelProbes: (id: number, o: Opts) => api<ChannelProbe[]>(`/api/v1/admin/notification-channels/${id}/probes`, o),
  outbox: (params: Params, o: Opts) => api<Paginated<Outbox>>('/api/v1/admin/outbox', { query: params, signal: o.signal }),
  escalationRules: (o: Opts) => fetchAll<AutoEscalationRule>('/api/v1/auto-escalation-rules', {}, o),
}
