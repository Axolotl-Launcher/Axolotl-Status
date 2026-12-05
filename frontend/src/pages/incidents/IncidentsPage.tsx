import { useQuery } from '@tanstack/react-query'
import { Siren } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { listQueryDefaults, POLL } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import { useAuth } from '../../auth/AuthContext'
import { Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { Segmented } from '../../components/Field'
import { Pagination } from '../../components/Pagination'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { Pill, SeverityBadge, StagePill } from '../../components/StatusPill'
import { TimeAgo, useNow } from '../../components/TimeAgo'
import { formatDuration, parseDate } from '../../lib/format'
import { DeclareIncidentDialog } from './DeclareIncidentDialog'

type Filter = 'open' | 'resolved' | 'all'
const PAGE_SIZE = 50

export function IncidentsPage() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const now = useNow()
  const [params, setParams] = useSearchParams()
  const [declaring, setDeclaring] = useState(false)
  const filter = (params.get('filter') as Filter | null) ?? 'open'
  const page = Number(params.get('page') ?? 1) || 1

  const query = { page, page_size: PAGE_SIZE }
  const incidents = useQuery({
    queryKey: keys.incidentList(query),
    queryFn: ({ signal }) => fetchers.incidents(query, { signal }),
    refetchInterval: POLL.episodes,
    ...listQueryDefaults,
  })

  const data = incidents.data
  // The API has no server-side filters yet, so filtering applies to the current page only.
  const rows = (data?.results ?? []).filter((incident) =>
    filter === 'all' ? true : filter === 'open' ? incident.resolved_at === null : incident.resolved_at !== null,
  )

  const setFilter = (value: Filter) => {
    const next = new URLSearchParams(params)
    if (value === 'open') next.delete('filter')
    else next.set('filter', value)
    setParams(next, { replace: true })
  }

  return (
    <>
      <Topbar
        title="事故"
        actions={
          can('incident:write') && (
            <Button variant="primary" icon={<Siren />} onClick={() => setDeclaring(true)}>
              声明事故
            </Button>
          )
        }
      />
      <div className="content">
        <div className="page-header">
          <div>
            <h1 className="page-title">事故</h1>
            <p className="page-desc">事故发布后才会出现在公开状态页；结案后释放关联组件的状态。</p>
          </div>
        </div>
        <div className="card card-flush">
          <div className="toolbar">
            <Segmented<Filter>
              label="事故筛选"
              value={filter}
              onChange={setFilter}
              options={[
                { value: 'open', label: '进行中' },
                { value: 'resolved', label: '已解决' },
                { value: 'all', label: '全部' },
              ]}
            />
            {filter !== 'all' && data && data.total > data.results.length && <span className="field-hint">筛选只作用于当前页</span>}
          </div>
          {incidents.isPending ? (
            <LoadingBlock />
          ) : incidents.isError && !data ? (
            <ErrorState error={incidents.error} onRetry={() => incidents.refetch()} />
          ) : rows.length === 0 ? (
            <EmptyState
              icon={<Siren />}
              title={data?.total ? (filter === 'open' ? '没有进行中的事故' : filter === 'resolved' ? '没有已解决的事故' : '没有事故') : '还没有事故'}
              description={data?.total ? undefined : '从 Episode 升级，或直接声明一个事故。'}
              action={
                !data?.total &&
                can('incident:write') && (
                  <Button variant="primary" icon={<Siren />} onClick={() => setDeclaring(true)}>
                    声明事故
                  </Button>
                )
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>事故</th>
                    <th>严重级别</th>
                    <th>阶段</th>
                    <th>发布</th>
                    <th>受影响组件</th>
                    <th>开始</th>
                    <th className="num">持续</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((incident) => {
                    const start = parseDate(incident.started_at ?? incident.created_at)
                    const end = parseDate(incident.resolved_at) ?? new Date(now)
                    return (
                      <tr key={incident.id} className="row-link" onClick={() => navigate(`/app/incidents/${incident.id}`)}>
                        <td style={{ maxWidth: 360 }}>
                          <Link to={`/app/incidents/${incident.id}`} className="cell-main truncate" style={{ display: 'block' }} onClick={(e) => e.stopPropagation()}>
                            {incident.title}
                          </Link>
                          <div className="cell-sub tabular">#{incident.id}</div>
                        </td>
                        <td>
                          <SeverityBadge severity={incident.severity} />
                        </td>
                        <td>
                          <StagePill stage={incident.stage} />
                        </td>
                        <td>{incident.is_public ? <Pill tone="brand">已发布</Pill> : <Pill tone="neutral">草稿</Pill>}</td>
                        <td className="muted" style={{ maxWidth: 220 }}>
                          <span className="truncate" style={{ display: 'block' }}>
                            {incident.components.length ? incident.components.map((c) => c.name).join('、') : '—'}
                          </span>
                        </td>
                        <td className="muted">
                          <TimeAgo value={incident.started_at} />
                        </td>
                        <td className="num">{start ? formatDuration((end.getTime() - start.getTime()) / 1000) : '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {data && data.total > PAGE_SIZE && (
            <Pagination
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              onChange={(next) => {
                const nextParams = new URLSearchParams(params)
                nextParams.set('page', String(next))
                setParams(nextParams, { replace: true })
              }}
            />
          )}
        </div>
      </div>
      {can('incident:write') && <DeclareIncidentDialog open={declaring} onClose={() => setDeclaring(false)} />}
    </>
  )
}
