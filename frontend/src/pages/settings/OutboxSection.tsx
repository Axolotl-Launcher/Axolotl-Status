import { useQuery } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useState } from 'react'
import { listQueryDefaults } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Outbox } from '../../api/types'
import { Pagination } from '../../components/Pagination'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { formatDateTime } from '../../lib/format'
import type { Tone } from '../../lib/status'
import { Clip, SectionCard } from './shared'

const PAGE_SIZE = 50

const STATUS: Record<Outbox['status'], { label: string; tone: Tone }> = {
  pending: { label: '待发送', tone: 'neutral' },
  sending: { label: '发送中', tone: 'info' },
  sent: { label: '已发送', tone: 'success' },
  failed: { label: '失败重试', tone: 'warning' },
  dead: { label: '已放弃', tone: 'danger' },
}

export function OutboxSection() {
  const [page, setPage] = useState(1)
  const [status, setStatus] = useState('')
  const params = { page, page_size: PAGE_SIZE, status: status || undefined }
  const outbox = useQuery({ queryKey: keys.admin('outbox', params), queryFn: ({ signal }) => fetchers.outbox(params, { signal }), refetchInterval: 30_000, ...listQueryDefaults })

  return (
    <SectionCard
      flush
      title="通知发件箱"
      description="通知投递队列，仅供排查。失败的通知会按退避策略重试。"
      actions={
        <select
          className="select"
          style={{ width: 140, height: 32 }}
          aria-label="按状态筛选"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setPage(1)
          }}
        >
          <option value="">全部状态</option>
          {Object.entries(STATUS).map(([value, meta]) => (
            <option key={value} value={value}>
              {meta.label}
            </option>
          ))}
        </select>
      }
    >
      {outbox.isPending ? (
        <LoadingBlock />
      ) : outbox.isError ? (
        <ErrorState error={outbox.error} onRetry={() => outbox.refetch()} />
      ) : outbox.data.results.length === 0 ? (
        <EmptyState icon={<Send />} title={status ? '没有符合条件的通知' : '发件箱为空'} />
      ) : (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>创建时间</th>
                  <th>渠道 / 收件人</th>
                  <th>事件</th>
                  <th>状态</th>
                  <th className="num">尝试</th>
                  <th>下次尝试</th>
                  <th>最后错误</th>
                  <th>发送时间</th>
                </tr>
              </thead>
              <tbody>
                {outbox.data.results.map((item) => {
                  const meta = STATUS[item.status] ?? { label: item.status, tone: 'neutral' as Tone }
                  return (
                    <tr key={item.id}>
                      <td className="nowrap">{formatDateTime(item.created_at, undefined, true)}</td>
                      <td>
                        <div className="cell-main">
                          <Clip text={item.channel_name || '订阅者邮件'} max={170} />
                        </div>
                        <div className="cell-sub">
                          <Clip text={item.recipient} max={170} />
                        </div>
                      </td>
                      <td>
                        <code className="mono">{item.event_type}</code>
                      </td>
                      <td>
                        <Pill tone={meta.tone} dot>
                          {meta.label}
                        </Pill>
                      </td>
                      <td className="num">{item.attempts}</td>
                      <td className="nowrap cell-sub">{item.status === 'sent' || item.status === 'dead' ? '—' : formatDateTime(item.next_attempt_at)}</td>
                      <td>
                        <Clip text={item.last_error} max={160} />
                      </td>
                      <td className="nowrap cell-sub">{formatDateTime(item.sent_at)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <Pagination page={outbox.data.page} pageSize={outbox.data.page_size} total={outbox.data.total} onChange={setPage} />
        </>
      )}
    </SectionCard>
  )
}
