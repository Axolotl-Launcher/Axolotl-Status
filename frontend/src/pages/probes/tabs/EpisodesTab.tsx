import { useQuery } from '@tanstack/react-query'
import { AlertOctagon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { listQueryDefaults, POLL } from '../../../api/hooks'
import { fetchers, keys } from '../../../api/queries'
import { Pagination } from '../../../components/Pagination'
import { EmptyState, ErrorState, LoadingBlock } from '../../../components/States'
import { FlappingBadge, Pill, UnconfirmedBadge } from '../../../components/StatusPill'
import { formatDateTime, formatDuration } from '../../../lib/format'
import { errorClassLabel } from '../../../lib/status'

const PAGE_SIZE = 20

export function EpisodesTab({ probeId }: { probeId: number }) {
  const [page, setPage] = useState(1)
  const params = { probe_id: probeId, page, page_size: PAGE_SIZE }
  const list = useQuery({
    queryKey: keys.episodeList(params),
    queryFn: ({ signal }) => fetchers.episodes(params, { signal }),
    refetchInterval: POLL.episodes,
    ...listQueryDefaults,
  })
  const rows = list.data?.results ?? []

  return (
    <div className="card card-flush">
      {list.isPending ? (
        <LoadingBlock />
      ) : list.isError && !list.data ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState icon={<AlertOctagon />} title="没有 episode" description="探测确认故障后会在这里记录一次 episode，恢复后自动关闭。" />
      ) : (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: 70 }}>ID</th>
                  <th>状态</th>
                  <th>首次失败</th>
                  <th>转为故障</th>
                  <th>结束</th>
                  <th className="num">持续</th>
                  <th>原因</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((ep) => (
                  <tr key={ep.id}>
                    <td className="tabular">
                      <Link to={`/app/episodes?probe_id=${probeId}`}>#{ep.id}</Link>
                    </td>
                    <td>
                      <div className="row row-wrap" style={{ gap: 4 }}>
                        {ep.state === 'open' ? (
                          <Pill tone="danger" dot>
                            进行中
                          </Pill>
                        ) : (
                          <Pill tone="neutral">已关闭</Pill>
                        )}
                        {ep.unconfirmed && <UnconfirmedBadge />}
                        {ep.flapping && <FlappingBadge />}
                      </div>
                    </td>
                    <td className="tabular nowrap field-hint">{formatDateTime(ep.started_at)}</td>
                    <td className="tabular nowrap field-hint">{formatDateTime(ep.state_changed_at)}</td>
                    <td className="tabular nowrap field-hint">{ep.ended_at ? formatDateTime(ep.ended_at) : '—'}</td>
                    <td className="num">{formatDuration(ep.duration_seconds)}</td>
                    <td className="field-hint">{errorClassLabel(ep.cause_error_class)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={list.data?.total ?? 0} onChange={setPage} />
        </>
      )}
    </div>
  )
}
