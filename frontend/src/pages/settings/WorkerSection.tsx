import { useQuery } from '@tanstack/react-query'
import { Server } from 'lucide-react'
import { fetchers, keys } from '../../api/queries'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { TimeAgo } from '../../components/TimeAgo'
import { Clip, SectionCard } from './shared'

export function WorkerSection() {
  const worker = useQuery({ queryKey: keys.admin('worker'), queryFn: ({ signal }) => fetchers.worker({ signal }), refetchInterval: 20_000 })

  return (
    <SectionCard flush title="Worker 节点" description="probe_worker 与 housekeeping 进程的心跳。45 秒内无心跳视为不健康。每 20 秒刷新。">
      {worker.isPending ? (
        <LoadingBlock />
      ) : worker.isError ? (
        <ErrorState error={worker.error} onRetry={() => worker.refetch()} />
      ) : worker.data.workers.length === 0 ? (
        <EmptyState icon={<Server />} title="没有节点心跳" description="请确认 probe_worker 与 housekeeping 进程已启动。没有节点时所有探测状态都不是最新的。" />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>节点</th>
                <th>健康</th>
                <th>最后心跳</th>
                <th>版本</th>
                <th className="num">运行中</th>
                <th className="num">队列</th>
                <th className="num">Python</th>
                <th className="num">跳过</th>
                <th className="num">时钟偏移</th>
              </tr>
            </thead>
            <tbody>
              {worker.data.workers.map((row) => (
                <tr key={row.node}>
                  <td className="cell-main">
                    <Clip text={row.node} max={240} mono />
                  </td>
                  <td>{row.healthy ? <Pill tone="success" dot>健康</Pill> : <Pill tone="danger" dot>失联</Pill>}</td>
                  <td>
                    <TimeAgo value={row.last_seen_at} />
                  </td>
                  <td>
                    <Clip text={row.version} max={120} mono />
                  </td>
                  <td className="num">{row.running_count}</td>
                  <td className="num">{row.queue_depth}</td>
                  <td className="num">{row.python_running}</td>
                  <td className="num">{row.skipped_total}</td>
                  <td className={`num ${Math.abs(row.clock_skew_ms) > 1000 ? 'settings-warn-text' : ''}`}>{row.clock_skew_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </SectionCard>
  )
}
