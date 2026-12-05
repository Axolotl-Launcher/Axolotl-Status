import { useQuery } from '@tanstack/react-query'
import { ScrollText } from 'lucide-react'
import { useState } from 'react'
import { listQueryDefaults } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import { Pagination } from '../../components/Pagination'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { formatDateTime } from '../../lib/format'
import { Clip, JsonDetails, SectionCard } from './shared'

const PAGE_SIZE = 50

export function AuditSection() {
  const [page, setPage] = useState(1)
  const params = { page, page_size: PAGE_SIZE }
  const logs = useQuery({ queryKey: keys.admin('audit-logs', params), queryFn: ({ signal }) => fetchers.auditLogs(params, { signal }), ...listQueryDefaults })

  return (
    <SectionCard flush title="审计日志" description="管理操作记录：用户、保留策略、清理等。">
      {logs.isPending ? (
        <LoadingBlock />
      ) : logs.isError ? (
        <ErrorState error={logs.error} onRetry={() => logs.refetch()} />
      ) : logs.data.results.length === 0 ? (
        <EmptyState icon={<ScrollText />} title="还没有审计记录" />
      ) : (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>时间</th>
                  <th>操作者</th>
                  <th>操作</th>
                  <th>目标</th>
                  <th>详情</th>
                </tr>
              </thead>
              <tbody>
                {logs.data.results.map((log) => (
                  <tr key={log.id} style={{ verticalAlign: 'top' }}>
                    <td className="nowrap">{formatDateTime(log.created_at, undefined, true)}</td>
                    <td>{log.actor_username || <span className="faint">系统</span>}</td>
                    <td>
                      <code className="mono">{log.action}</code>
                    </td>
                    <td>{log.target_type ? <Clip text={`${log.target_type}${log.target_id ? `#${log.target_id}` : ''}`} max={180} mono /> : <span className="faint">—</span>}</td>
                    <td>
                      <JsonDetails value={log.detail} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={logs.data.page} pageSize={logs.data.page_size} total={logs.data.total} onChange={setPage} />
        </>
      )}
    </SectionCard>
  )
}
