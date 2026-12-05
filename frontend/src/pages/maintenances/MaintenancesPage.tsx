import { useQuery } from '@tanstack/react-query'
import { CalendarClock, Pencil, Play, Plus, Square, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api/client'
import { POLL, useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Maintenance } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { ActionMenu } from '../../components/Menu'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { Pill } from '../../components/StatusPill'
import { MaintenanceDialog } from './MaintenanceDialog'
import { describeDuration, describeSchedule, STRATEGY_LABEL } from './schedule'

export function MaintenancesPage() {
  const { can } = useAuth()
  const canWrite = can('maintenance:write')
  const [editing, setEditing] = useState<Maintenance | null>(null)
  const [creating, setCreating] = useState(false)
  const [deleting, setDeleting] = useState<Maintenance | null>(null)

  const list = useQuery({ queryKey: keys.maintenances, queryFn: ({ signal }) => fetchers.maintenances({ signal }), refetchInterval: POLL.probes })
  const active = useQuery({
    queryKey: [...keys.maintenances, 'active'],
    queryFn: ({ signal }) => fetchers.activeMaintenances({ signal }),
    refetchInterval: POLL.statusBar,
  })
  const activeIds = new Set((active.data?.maintenances ?? []).map((item) => item.id))

  const patch = useAction(
    ({ id, body }: { id: number; body: Record<string, unknown> }) => api<Maintenance>(`/api/v1/maintenances/${id}`, { method: 'PATCH', body }),
    { invalidate: [keys.maintenances, keys.statusBar], success: '已更新' },
  )
  const remove = useAction((id: number) => api(`/api/v1/maintenances/${id}`, { method: 'DELETE' }), {
    invalidate: [keys.maintenances, keys.statusBar],
    success: '维护窗口已删除',
    toastError: false,
  })

  const items = list.data ?? []

  return (
    <>
      <Topbar
        title="维护"
        actions={
          canWrite && (
            <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
              新建维护窗口
            </Button>
          )
        }
      />
      <div className="content">
        <div className="page-header">
          <div>
            <h1 className="page-title">维护窗口</h1>
            <p className="page-desc">维护期间关联探测显示为“维护中”，失败不计入故障与可用率。所有时间按各窗口自己的时区显示。</p>
          </div>
        </div>
        <div className="card card-flush">
          {list.isPending ? (
            <LoadingBlock />
          ) : list.isError && !list.data ? (
            <ErrorState error={list.error} onRetry={() => list.refetch()} />
          ) : items.length === 0 ? (
            <EmptyState
              icon={<CalendarClock />}
              title="还没有维护窗口"
              description="为计划内的变更创建维护窗口，避免产生误报。"
              action={
                canWrite && (
                  <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
                    新建维护窗口
                  </Button>
                )
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>名称</th>
                    <th>策略</th>
                    <th>时间安排</th>
                    <th>时长</th>
                    <th>时区</th>
                    <th className="num">探测</th>
                    <th>启用</th>
                    {canWrite && <th aria-label="操作" />}
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => {
                    const running = activeIds.has(item.id)
                    const manualRunning = item.strategy === 'manual' && running
                    const pendingBody = patch.isPending && patch.variables?.id === item.id ? patch.variables.body : null
                    const active = pendingBody && 'active' in pendingBody ? !!pendingBody.active : !!item.active
                    return (
                      <tr key={item.id}>
                        <td style={{ maxWidth: 260 }}>
                          <div className="row">
                            <span className="cell-main truncate">{item.name}</span>
                            {running && (
                              <Pill tone="info" dot>
                                进行中
                              </Pill>
                            )}
                          </div>
                        </td>
                        <td className="muted nowrap">{STRATEGY_LABEL[item.strategy] ?? item.strategy}</td>
                        <td className="tabular" style={{ maxWidth: 300 }}>
                          <span className="truncate" style={{ display: 'block' }} title={describeSchedule(item)}>
                            {describeSchedule(item)}
                          </span>
                        </td>
                        <td className="muted nowrap">{describeDuration(item)}</td>
                        <td className="muted mono nowrap">{item.timezone || 'UTC'}</td>
                        <td className="num">{item.probes?.length ?? 0}</td>
                        <td>
                          {canWrite ? (
                            <label className="switch" title={active ? '已启用' : '已停用'}>
                              <input
                                type="checkbox"
                                checked={active}
                                aria-label={`启用 ${item.name}`}
                                onChange={(e) => patch.mutate({ id: item.id, body: { active: e.target.checked } })}
                              />
                              <span aria-hidden />
                            </label>
                          ) : item.active ? (
                            <Pill tone="success">已启用</Pill>
                          ) : (
                            <Pill tone="neutral">已停用</Pill>
                          )}
                        </td>
                        {canWrite && (
                          <td>
                            <div className="row" style={{ justifyContent: 'flex-end' }}>
                              {item.strategy === 'manual' && !manualRunning && (
                                <Button
                                  size="sm"
                                  icon={<Play />}
                                  onClick={() => patch.mutate({ id: item.id, body: { start_at: new Date().toISOString(), end_at: null, active: true } })}
                                >
                                  开始
                                </Button>
                              )}
                              {manualRunning && (
                                <Button size="sm" icon={<Square />} onClick={() => patch.mutate({ id: item.id, body: { end_at: new Date().toISOString() } })}>
                                  结束
                                </Button>
                              )}
                              <ActionMenu
                                actions={[
                                  { label: '编辑', icon: <Pencil />, onSelect: () => setEditing(item) },
                                  'sep',
                                  { label: '删除', icon: <Trash2 />, danger: true, onSelect: () => setDeleting(item) },
                                ]}
                              />
                            </div>
                          </td>
                        )}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
      {canWrite && (
        <>
          <MaintenanceDialog open={creating || editing !== null} item={editing} onClose={() => {
              setCreating(false)
              setEditing(null)
            }} />
          <ConfirmDialog
            open={deleting !== null}
            onClose={() => setDeleting(null)}
            onConfirm={() => remove.mutateAsync(deleting!.id)}
            title={`删除维护窗口“${deleting?.name ?? ''}”？`}
            description="删除后关联探测立即退出维护状态，此操作无法撤销。"
            confirmLabel="删除"
            danger
          />
        </>
      )}
    </>
  )
}
