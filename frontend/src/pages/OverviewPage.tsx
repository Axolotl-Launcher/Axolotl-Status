import { useQuery } from '@tanstack/react-query'
import { Activity, AlertOctagon, CalendarClock, CheckCircle2, Clock, Plus, Siren } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { POLL } from '../api/hooks'
import { fetchers, keys } from '../api/queries'
import type { ProbeStatusName, StatusBar } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { Topbar, useStatusBar } from '../components/AppShell'
import { Button } from '../components/Button'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { ExternalBadge, FlappingBadge, Pill, ProbeStatusDot, ProbeStatusPill, SeverityBadge, StagePill, UnconfirmedBadge } from '../components/StatusPill'
import { TimeAgo } from '../components/TimeAgo'
import { formatDateTime, formatDuration, formatTime } from '../lib/format'
import { errorClassLabel, PROBE_STATE, type ProbeDisplayState } from '../lib/status'
import { DeclareIncidentDialog } from './incidents/DeclareIncidentDialog'

function displayState(status: ProbeStatusName): ProbeDisplayState {
  return status in PROBE_STATE ? status : 'unknown'
}

export function OverviewPage() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const [declaring, setDeclaring] = useState(false)
  const statusBar = useStatusBar()

  return (
    <>
      <Topbar
        title="总览"
        actions={
          <>
            {can('probe:write') && (
              <Button icon={<Plus />} onClick={() => navigate('/app/probes/new')}>
                创建探测
              </Button>
            )}
            {can('incident:write') && (
              <Button variant="primary" icon={<Siren />} onClick={() => setDeclaring(true)}>
                声明事故
              </Button>
            )}
          </>
        }
      />
      <div className="content stack stack-lg">
        {statusBar.isPending ? (
          <div className="card">
            <LoadingBlock />
          </div>
        ) : statusBar.isError && !statusBar.data ? (
          <div className="card">
            <ErrorState error={statusBar.error} onRetry={() => statusBar.refetch()} />
          </div>
        ) : (
          <>
            <StatusStrip bar={statusBar.data} />
            <StatCards bar={statusBar.data} />
            <RecentFailures bar={statusBar.data} />
          </>
        )}
        <div className="overview-split">
          <OpenIncidents />
          <ActiveMaintenanceCard />
        </div>
      </div>
      {can('incident:write') && <DeclareIncidentDialog open={declaring} onClose={() => setDeclaring(false)} />}
    </>
  )
}

function StatusStrip({ bar }: { bar: StatusBar }) {
  const items: Array<{ label: string; value: number; tone?: 'danger' | 'warning' | 'flapping' | 'unknown' | 'maint' }> = [
    { label: '失败', value: bar.failing_probes, tone: 'danger' },
    { label: '外部故障', value: bar.external_failing_probes ?? 0, tone: 'maint' },
    { label: '确认中', value: bar.pending_probes, tone: 'warning' },
    { label: '未确认', value: bar.unconfirmed_episodes, tone: 'warning' },
    { label: '事故', value: bar.open_incidents, tone: 'danger' },
    { label: '抖动', value: bar.flapping_episodes, tone: 'flapping' },
    { label: '盲区', value: bar.blind_probes, tone: 'unknown' },
    { label: '维护中', value: bar.maintenance_probes, tone: 'maint' },
  ]
  const nodeHealthy = bar.node.status === 'healthy'
  return (
    <div className="card">
      <div className="statusbar">
        {items.map((item) => (
          <span key={item.label} className={`statusbar-item ${item.value > 0 && item.tone ? `count-${item.tone}` : ''}`}>
            <b>{item.value}</b>
            {item.label}
          </span>
        ))}
        <span className="spacer" />
        <span className="statusbar-item">
          <span className={`status-dot ${nodeHealthy ? 'dot-up' : 'dot-down'}`} aria-hidden />
          节点 {nodeHealthy ? '正常' : '不可用'}
          {nodeHealthy && bar.node.running_count > 0 && <span className="faint">· 运行中 {bar.node.running_count}</span>}
          {bar.node.queue_depth > 0 && <span className="faint">· 队列 {bar.node.queue_depth}</span>}
        </span>
        <span className="statusbar-sep" aria-hidden />
        <span className="statusbar-item" title={formatDateTime(bar.generated_at, undefined, true)}>
          <Clock size={14} aria-hidden />
          更新于 {formatTime(bar.generated_at)}
        </span>
      </div>
    </div>
  )
}

function StatCards({ bar }: { bar: StatusBar }) {
  const cards = [
    { label: '失败探测', value: bar.failing_probes, to: '/app/probes?status=down', icon: <Activity size={14} />, tone: bar.failing_probes > 0 ? 'is-danger' : '', sub: bar.external_failing_probes ? `另有 ${bar.external_failing_probes} 个外部依赖故障（非我方）` : '当前状态为故障（不含外部依赖）' },
    { label: '确认中', value: bar.pending_probes, to: '/app/probes?status=pending', icon: <Clock size={14} />, tone: bar.pending_probes > 0 ? 'is-warning' : '', sub: '失败待确认，尚未判定为故障' },
    { label: '进行中事故', value: bar.open_incidents, to: '/app/incidents', icon: <Siren size={14} />, tone: bar.open_incidents > 0 ? 'is-danger' : '', sub: '尚未结案' },
    { label: '未确认 Episodes', value: bar.unconfirmed_episodes, to: '/app/episodes?unconfirmed=true', icon: <AlertOctagon size={14} />, tone: bar.unconfirmed_episodes > 0 ? 'is-warning' : '', sub: '等待人工确认' },
  ]
  return (
    <div className="stat-grid">
      {cards.map((card) => (
        <Link key={card.label} to={card.to} className="card stat-card">
          <span className="stat-label">
            {card.icon}
            {card.label}
          </span>
          <span className={`stat-value ${card.tone}`}>{card.value}</span>
          <span className="stat-sub">{card.sub}</span>
        </Link>
      ))}
    </div>
  )
}

function RecentFailures({ bar }: { bar: StatusBar }) {
  return (
    <div className="card card-flush">
      <div className="card-header">
        <h2 className="card-title">最近失败</h2>
        <Link to="/app/probes?status=down" className="muted" style={{ fontSize: 13 }}>
          查看全部探测
        </Link>
      </div>
      {bar.top_failures.length === 0 ? (
        <EmptyState icon={<CheckCircle2 />} title="没有失败或确认中的探测" description="所有活跃探测最近一次判定均未失败。未知与暂停的探测不在此列。" />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>探测</th>
                <th>状态</th>
                <th>错误类型</th>
                <th>开始于</th>
                <th>标记</th>
                <th>Episode</th>
              </tr>
            </thead>
            <tbody>
              {bar.top_failures.map((item) => {
                const state = displayState(item.status)
                return (
                  <tr key={item.probe_id}>
                    <td>
                      <div className="row" style={{ gap: 10 }}>
                        <ProbeStatusDot state={state} />
                        <Link to={`/app/probes/${item.probe_id}`} className="cell-main">
                          {item.name}
                        </Link>
                      </div>
                    </td>
                    <td>
                      <ProbeStatusPill state={state} />
                    </td>
                    <td className="muted">{errorClassLabel(item.error_class)}</td>
                    <td className="muted">
                      <TimeAgo value={item.since} />
                    </td>
                    <td>
                      <div className="row">
                        {item.unconfirmed && <UnconfirmedBadge />}
                        {item.flapping && <FlappingBadge />}
                        {item.external && <ExternalBadge compact />}
                        {!item.unconfirmed && !item.flapping && !item.external && <span className="faint">—</span>}
                      </div>
                    </td>
                    <td>
                      {item.episode_id ? (
                        <Link to={`/app/episodes?probe_id=${item.probe_id}`} className="tabular">
                          #{item.episode_id}
                        </Link>
                      ) : (
                        <span className="faint">—</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function OpenIncidents() {
  const query = useQuery({
    queryKey: keys.incidentList({ page_size: 50 }),
    queryFn: ({ signal }) => fetchers.incidents({ page_size: 50 }, { signal }),
    refetchInterval: POLL.statusBar,
  })
  const open = (query.data?.results ?? []).filter((incident) => incident.resolved_at === null)
  return (
    <div className="card card-flush">
      <div className="card-header">
        <h2 className="card-title">进行中的事故</h2>
        <Link to="/app/incidents" className="muted" style={{ fontSize: 13 }}>
          全部事故
        </Link>
      </div>
      {query.isPending ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : open.length === 0 ? (
        <EmptyState icon={<CheckCircle2 />} title="没有进行中的事故" />
      ) : (
        <ul className="overview-list">
          {open.map((incident) => (
            <li key={incident.id}>
              <Link to={`/app/incidents/${incident.id}`} className="overview-list-item">
                <div className="overview-list-main">
                  <span className="cell-main truncate">{incident.title}</span>
                  <span className="cell-sub">
                    开始于 <TimeAgo value={incident.started_at} /> · 持续 {formatDuration((Date.now() - new Date(incident.started_at ?? incident.created_at).getTime()) / 1000)}
                  </span>
                </div>
                <div className="row">
                  <SeverityBadge severity={incident.severity} />
                  <StagePill stage={incident.stage} />
                  {!incident.is_public && <Pill tone="neutral">草稿</Pill>}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ActiveMaintenanceCard() {
  const query = useQuery({
    queryKey: [...keys.maintenances, 'active'],
    queryFn: ({ signal }) => fetchers.activeMaintenances({ signal }),
    refetchInterval: POLL.statusBar,
  })
  const items = query.data?.maintenances ?? []
  return (
    <div className="card card-flush">
      <div className="card-header">
        <h2 className="card-title">当前维护窗口</h2>
        <Link to="/app/maintenances" className="muted" style={{ fontSize: 13 }}>
          管理维护
        </Link>
      </div>
      {query.isPending ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState icon={<CalendarClock />} title="当前没有进行中的维护" />
      ) : (
        <ul className="overview-list">
          {items.map((item) => (
            <li key={item.id}>
              <Link to="/app/maintenances" className="overview-list-item">
                <div className="overview-list-main">
                  <span className="cell-main truncate">{item.name}</span>
                  <span className="cell-sub">
                    {item.end_at ? `至 ${formatDateTime(item.end_at)}` : '无固定结束时间'} · {item.probes.length} 个探测
                  </span>
                </div>
                <Pill tone="info" dot>
                  维护中
                </Pill>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
