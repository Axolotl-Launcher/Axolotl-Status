import { useQuery } from '@tanstack/react-query'
import { AlertOctagon, ArrowUpRight, Check, CheckCircle2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, ApiError } from '../../api/client'
import { listQueryDefaults, POLL, useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Episode } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { Segmented } from '../../components/Field'
import { Pagination } from '../../components/Pagination'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { ExternalBadge, FlappingBadge, Pill, UnconfirmedBadge } from '../../components/StatusPill'
import { TimeAgo } from '../../components/TimeAgo'
import { useToast } from '../../components/Toast'
import { formatDateTime, formatDuration } from '../../lib/format'
import { errorClassLabel } from '../../lib/status'
import { EscalateDialog } from './EscalateDialog'

const PAGE_SIZE = 20
type StateFilter = 'open' | 'closed' | 'all'

export function EpisodesPage() {
  const { can } = useAuth()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const [escalating, setEscalating] = useState<Episode | null>(null)

  const state = (params.get('state') as StateFilter | null) ?? 'all'
  const unconfirmed = params.get('unconfirmed') === 'true'
  const flapping = params.get('flapping') === 'true'
  const probeId = params.get('probe_id') ?? ''
  const page = Number(params.get('page') ?? 1) || 1

  const update = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(patch)) {
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
    }
    if (!('page' in patch)) next.delete('page')
    setParams(next, { replace: true })
  }

  const query = {
    state: state === 'all' ? undefined : state,
    unconfirmed: unconfirmed ? 'true' : undefined,
    flapping: flapping ? 'true' : undefined,
    probe_id: probeId || undefined,
    page,
    page_size: PAGE_SIZE,
  }
  const episodes = useQuery({
    queryKey: keys.episodeList(query),
    queryFn: ({ signal }) => fetchers.episodes(query, { signal }),
    refetchInterval: POLL.episodes,
    ...listQueryDefaults,
  })
  const probes = useQuery({ queryKey: [...keys.probes, 'all'], queryFn: ({ signal }) => fetchers.allProbes({ signal }), staleTime: 60_000 })

  const confirm = useAction((id: number) => api<Episode>(`/api/v1/episodes/${id}/confirm`, { method: 'POST' }), {
    invalidate: [keys.episodes, keys.statusBar, keys.probes],
    success: 'Episode 已确认',
    toastError: false,
  })

  const onConfirm = async (episode: Episode) => {
    try {
      await confirm.mutateAsync(episode.id)
    } catch (err) {
      // Confirming a closed episode is rejected (400 validation / 409 invalid_state).
      if (err instanceof ApiError && (err.code === 'invalid_state' || err.code === 'validation_error')) {
        toast.error(new Error('该 Episode 已结束，无需确认'))
        void episodes.refetch()
      } else toast.error(err)
    }
  }

  const filtered = state !== 'all' || unconfirmed || flapping || !!probeId
  const data = episodes.data
  const canWrite = can('episode:write')

  return (
    <>
      <Topbar title="Episodes" />
      <div className="content">
        <div className="page-header">
          <div>
            <h1 className="page-title">Episodes 收件箱</h1>
            <p className="page-desc">每个 Episode 是一段连续失败。未确认的异常需要人工确认，或升级为事故。</p>
          </div>
        </div>
        <div className="card card-flush">
          <div className="toolbar">
            <Segmented<StateFilter>
              label="状态"
              value={state}
              onChange={(value) => update({ state: value === 'all' ? null : value })}
              options={[
                { value: 'all', label: '全部' },
                { value: 'open', label: '进行中' },
                { value: 'closed', label: '已结束' },
              ]}
            />
            <label className="checkbox">
              <input type="checkbox" checked={unconfirmed} onChange={(e) => update({ unconfirmed: e.target.checked ? 'true' : null })} />
              仅未确认
            </label>
            <label className="checkbox">
              <input type="checkbox" checked={flapping} onChange={(e) => update({ flapping: e.target.checked ? 'true' : null })} />
              仅抖动
            </label>
            <span className="grow" />
            <select className="select" aria-label="按探测筛选" value={probeId} onChange={(e) => update({ probe_id: e.target.value || null })} style={{ maxWidth: 240 }}>
              <option value="">全部探测</option>
              {(probes.data ?? []).map((probe) => (
                <option key={probe.id} value={probe.id}>
                  {probe.name}
                </option>
              ))}
            </select>
          </div>
          {episodes.isPending ? (
            <LoadingBlock />
          ) : episodes.isError && !data ? (
            <ErrorState error={episodes.error} onRetry={() => episodes.refetch()} />
          ) : !data || data.results.length === 0 ? (
            filtered ? (
              <EmptyState
                icon={<AlertOctagon />}
                title="没有符合条件的 Episode"
                action={
                  <Button size="sm" onClick={() => setParams(new URLSearchParams(), { replace: true })}>
                    清除筛选
                  </Button>
                }
              />
            ) : (
              <EmptyState icon={<CheckCircle2 />} title="还没有 Episode" description="探测连续失败并达到确认阈值后，会在这里生成 Episode。" />
            )
          ) : (
            <>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>探测</th>
                      <th>状态</th>
                      <th>确认</th>
                      <th>错误类型</th>
                      <th>首次失败</th>
                      <th>转为故障</th>
                      <th className="num">持续</th>
                      {canWrite && <th aria-label="操作" />}
                    </tr>
                  </thead>
                  <tbody>
                    {data.results.map((episode) => (
                      <tr key={episode.id}>
                        <td>
                          <Link to={`/app/probes/${episode.probe}`} className="cell-main">
                            {episode.probe_name}
                          </Link>
                          <div className="cell-sub tabular">#{episode.id}</div>
                        </td>
                        <td>
                          <div className="row">
                            {episode.state === 'open' ? (
                              <Pill tone="danger" dot>
                                进行中
                              </Pill>
                            ) : (
                              <Pill tone="neutral">已结束</Pill>
                            )}
                            {episode.flapping && <FlappingBadge />}
                            {episode.probe_external && <ExternalBadge compact />}
                          </div>
                        </td>
                        <td>
                          {episode.probe_external ? (
                            <span className="cell-sub">无需确认</span>
                          ) : episode.unconfirmed ? (
                            <UnconfirmedBadge />
                          ) : episode.human_confirmed_at ? (
                            <span className="cell-sub" title={formatDateTime(episode.human_confirmed_at, undefined, true)}>
                              {episode.human_confirmed_by?.username ?? '—'} · <TimeAgo value={episode.human_confirmed_at} />
                            </span>
                          ) : (
                            <span className="faint">—</span>
                          )}
                        </td>
                        <td className="muted">{errorClassLabel(episode.cause_error_class)}</td>
                        <td className="muted">
                          <TimeAgo value={episode.started_at} />
                        </td>
                        <td className="muted">
                          <TimeAgo value={episode.state_changed_at} />
                        </td>
                        <td className="num">{formatDuration(episode.duration_seconds)}</td>
                        {canWrite && (
                          <td>
                            <div className="row" style={{ justifyContent: 'flex-end' }}>
                              {episode.unconfirmed && (
                                <Button size="sm" icon={<Check />} loading={confirm.isPending && confirm.variables === episode.id} onClick={() => onConfirm(episode)}>
                                  确认
                                </Button>
                              )}
                              {/* External (third-party) failures are never our incidents. */}
                              {!episode.probe_external && (
                                <Button size="sm" icon={<ArrowUpRight />} onClick={() => setEscalating(episode)}>
                                  升级
                                </Button>
                              )}
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={(next) => update({ page: String(next) })} />
            </>
          )}
        </div>
      </div>
      {canWrite && <EscalateDialog episode={escalating} onClose={() => setEscalating(null)} />}
    </>
  )
}
