import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { listQueryDefaults, POLL } from '../../../api/hooks'
import { keys, fetchers } from '../../../api/queries'
import { Segmented } from '../../../components/Field'
import { ErrorState, LoadingBlock, UnknownState } from '../../../components/States'
import { LatencyChart } from './LatencyChart'

type Range = '1h' | '24h' | '7d' | '30d'
type Granularity = 'minute' | 'hour' | 'day'

const RANGE_MS: Record<Range, number> = { '1h': 3_600_000, '24h': 86_400_000, '7d': 7 * 86_400_000, '30d': 30 * 86_400_000 }
const DEFAULT_GRANULARITY: Record<Range, Granularity> = { '1h': 'minute', '24h': 'hour', '7d': 'hour', '30d': 'day' }

export function LatencyTab({ probeId }: { probeId: number }) {
  const [range, setRange] = useState<Range>('24h')
  const [granularity, setGranularity] = useState<Granularity>('hour')

  const series = useQuery({
    queryKey: keys.probeSub(probeId, 'latency', { range, granularity }),
    queryFn: ({ signal }) => {
      const to = new Date()
      const from = new Date(to.getTime() - RANGE_MS[range])
      return fetchers.latency(probeId, { granularity, from: from.toISOString(), to: to.toISOString() }, { signal })
    },
    refetchInterval: POLL.latency,
    ...listQueryDefaults,
  })

  const buckets = series.data?.buckets ?? []
  const hasData = buckets.some((b) => b.avg !== null || b.p95 !== null)

  return (
    <div className="card">
      <div className="toolbar">
        <Segmented<Range>
          label="时间范围"
          value={range}
          onChange={(next) => {
            setRange(next)
            setGranularity(DEFAULT_GRANULARITY[next])
          }}
          options={[
            { value: '1h', label: '1 小时' },
            { value: '24h', label: '24 小时' },
            { value: '7d', label: '7 天' },
            { value: '30d', label: '30 天' },
          ]}
        />
        <Segmented<Granularity>
          label="聚合粒度"
          value={granularity}
          onChange={setGranularity}
          options={[
            { value: 'minute', label: '分钟' },
            { value: 'hour', label: '小时' },
            { value: 'day', label: '天' },
          ]}
        />
        <div className="grow" />
        {series.isFetching && <span className="spinner" aria-label="刷新中" />}
      </div>
      <div className="card-body">
        {series.isPending ? (
          <LoadingBlock />
        ) : series.isError && !series.data ? (
          <ErrorState error={series.error} onRetry={() => series.refetch()} />
        ) : !hasData ? (
          <UnknownState>这个时间范围内还没有延迟汇总数据。汇总由 housekeeping 进程定期生成，新探测通常需要等待几分钟。</UnknownState>
        ) : (
          <LatencyChart buckets={buckets} from={series.data.from} to={series.data.to} />
        )}
      </div>
    </div>
  )
}
