import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { listQueryDefaults } from '../../../api/hooks'
import { keys, fetchers } from '../../../api/queries'
import type { AvailabilityWindow } from '../../../api/types'
import { Segmented } from '../../../components/Field'
import { ErrorState, LoadingBlock } from '../../../components/States'
import { formatDateTime, formatDuration } from '../../../lib/format'

export function AvailabilityTab({ probeId }: { probeId: number }) {
  const [window, setWindow] = useState<AvailabilityWindow>('24h')
  const query = useQuery({
    queryKey: keys.probeSub(probeId, 'availability', { window }),
    queryFn: ({ signal }) => fetchers.availability(probeId, window, { signal }),
    ...listQueryDefaults,
  })
  const data = query.data
  const episode = data?.episode_duration
  const beats = data?.heartbeat_count

  return (
    <div className="card">
      <div className="toolbar">
        <Segmented<AvailabilityWindow>
          label="统计窗口"
          value={window}
          onChange={setWindow}
          options={[
            { value: '24h', label: '24 小时' },
            { value: '7d', label: '7 天' },
            { value: '30d', label: '30 天' },
            { value: '90d', label: '90 天' },
            { value: '1y', label: '1 年' },
          ]}
        />
        <div className="grow" />
        {data && (
          <span className="field-hint">
            {formatDateTime(data.from)} — {formatDateTime(data.to)}
          </span>
        )}
      </div>
      {query.isPending ? (
        <LoadingBlock />
      ) : query.isError && !data ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : (
        <div className="availability-grid">
          <section className="availability-block">
            <div className="section-label">按故障时长</div>
            {/* The backend formats availability; render `display` verbatim. */}
            <div className="availability-value">{episode?.value === null ? '—' : episode?.display}</div>
            <p className="field-hint">扣除维护时间后，episode 持续时长占观测时间的比例。盲区不计入观测时间。</p>
            <dl className="dl dl-compact">
              <dt>故障时长</dt>
              <dd className="tabular">{formatDuration(episode?.down_seconds ?? null)}</dd>
              <dt>盲区时长</dt>
              <dd className="tabular">{formatDuration(episode?.blind_seconds ?? null)}</dd>
              <dt>窗口长度</dt>
              <dd className="tabular">{formatDuration(episode?.window_seconds ?? null)}</dd>
            </dl>
          </section>
          <section className="availability-block">
            <div className="section-label">按心跳计数</div>
            <div className="availability-value">{beats?.value === null ? '—' : beats?.display}</div>
            <p className="field-hint">成功心跳占全部有效心跳的比例，维护期心跳不计入。</p>
            <dl className="dl dl-compact">
              <dt>正常</dt>
              <dd className="tabular">{beats?.up ?? '—'}</dd>
              <dt>故障</dt>
              <dd className="tabular">{beats?.down ?? '—'}</dd>
              <dt>确认中</dt>
              <dd className="tabular">{beats?.pending ?? '—'}</dd>
              <dt>维护中</dt>
              <dd className="tabular">{beats?.maintenance ?? '—'}</dd>
            </dl>
          </section>
        </div>
      )}
    </div>
  )
}
