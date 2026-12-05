import { useInfiniteQuery } from '@tanstack/react-query'
import { Activity } from 'lucide-react'
import { useState } from 'react'
import { POLL } from '../../../api/hooks'
import { keys, fetchers } from '../../../api/queries'
import type { Heartbeat, ProbeStatusName } from '../../../api/types'
import { Segmented } from '../../../components/Field'
import { CursorPager } from '../../../components/Pagination'
import { EmptyState, ErrorState, LoadingBlock } from '../../../components/States'
import { ProbeStatusPill } from '../../../components/StatusPill'
import { formatDateTime, formatMs } from '../../../lib/format'
import { errorClassLabel, PROBE_STATE } from '../../../lib/status'

type Filter = 'all' | 'down' | 'important'

const FILTER_PARAMS: Record<Filter, Record<string, string>> = {
  all: {},
  down: { status: 'down' },
  important: { important: 'true' },
}

/**
 * Keyset-paginated heartbeat stream. Every 10s react-query refetches the
 * loaded pages from the newest cursor, so new rows appear on top while older
 * pages stay loaded.
 */
export function HeartbeatsTab({ probeId }: { probeId: number }) {
  const [filter, setFilter] = useState<Filter>('all')
  const params = FILTER_PARAMS[filter]
  const stream = useInfiniteQuery({
    queryKey: keys.probeSub(probeId, 'heartbeats', params),
    queryFn: ({ pageParam, signal }) => fetchers.heartbeats(probeId, { ...params, limit: 100, cursor: pageParam ?? undefined }, { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
    refetchInterval: POLL.heartbeats,
  })

  const rows = stream.data?.pages.flatMap((page) => page.results) ?? []

  return (
    <div className="card card-flush">
      <div className="toolbar">
        <Segmented<Filter>
          label="心跳筛选"
          value={filter}
          onChange={setFilter}
          options={[
            { value: 'all', label: '全部' },
            { value: 'down', label: '仅失败' },
            { value: 'important', label: '重要' },
          ]}
        />
        <div className="grow" />
        <span className="field-hint">每 10 秒自动刷新</span>
      </div>
      {stream.isPending ? (
        <LoadingBlock />
      ) : stream.isError && !stream.data ? (
        <ErrorState error={stream.error} onRetry={() => stream.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState icon={<Activity />} title={filter === 'all' ? '还没有心跳' : '没有符合条件的心跳'} description={filter === 'all' ? '探测首次执行后，结果会出现在这里。' : '切换到「全部」查看所有记录。'} />
      ) : (
        <>
          <div className="table-wrap" style={{ maxHeight: 640 }}>
            <table className="table heartbeat-table">
              <thead>
                <tr>
                  <th style={{ width: 150 }}>时间</th>
                  <th style={{ width: 92 }}>状态</th>
                  <th className="num" style={{ width: 76 }}>
                    延迟
                  </th>
                  <th className="num" style={{ width: 56 }}>
                    HTTP
                  </th>
                  <th style={{ width: 96 }}>错误类</th>
                  <th>消息</th>
                  <th style={{ width: 110 }}>节点</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((hb) => (
                  <HeartbeatRow key={hb.id} hb={hb} />
                ))}
              </tbody>
            </table>
          </div>
          <CursorPager count={rows.length} hasMore={stream.hasNextPage} loading={stream.isFetchingNextPage} onMore={() => stream.fetchNextPage()} />
        </>
      )}
    </div>
  )
}

function HeartbeatRow({ hb }: { hb: Heartbeat }) {
  const status = (hb.status in PROBE_STATE ? hb.status : 'unknown') as ProbeStatusName | 'unknown'
  return (
    <tr className={hb.important ? 'hb-important' : undefined}>
      <td className="tabular nowrap">
        {formatDateTime(hb.checked_at, undefined, true)}
        {hb.important && <span className="hb-flag" title="状态变化点" />}
      </td>
      <td>
        <ProbeStatusPill state={status} />
      </td>
      <td className="num">{formatMs(hb.latency_ms)}</td>
      <td className="num">{hb.http_status ?? <span className="faint">—</span>}</td>
      <td className="field-hint">{hb.error_class && hb.error_class !== 'none' ? errorClassLabel(hb.error_class) : <span className="faint">—</span>}</td>
      <td style={{ maxWidth: 0 }}>
        <div className="truncate" title={hb.msg}>
          {hb.msg || <span className="faint">—</span>}
        </div>
      </td>
      <td className="field-hint truncate" style={{ maxWidth: 110 }} title={hb.probe_node}>
        {hb.probe_node || '—'}
      </td>
    </tr>
  )
}
