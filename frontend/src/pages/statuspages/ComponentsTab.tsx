import { useQuery } from '@tanstack/react-query'
import { Boxes, Eraser, History, Pencil, Plus, ShieldAlert, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Probe, StatusComponent } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { ActionMenu } from '../../components/Menu'
import { ComponentStatusPill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { UptimeBars } from '../../components/UptimeBars'
import { formatDateTime } from '../../lib/format'
import { componentStatusMeta } from '../../lib/status'
import { ComponentDialog, HistoryDialog, ManualStatusDialog, useAllProbes } from './ComponentDialogs'

export function ComponentsTab({ pageId, timeZone, canWrite }: { pageId: number; timeZone: string; canWrite: boolean }) {
  const components = useQuery({
    queryKey: keys.componentList(pageId),
    queryFn: ({ signal }) => fetchers.components(pageId, { signal }),
    refetchInterval: 30_000,
  })
  const probes = useAllProbes()
  const probeById = new Map((probes.data ?? []).map((probe) => [probe.id, probe]))

  const [editing, setEditing] = useState<StatusComponent | null>(null)
  const [creating, setCreating] = useState(false)
  const [manual, setManual] = useState<StatusComponent | null>(null)
  const [history, setHistory] = useState<StatusComponent | null>(null)
  const [deleting, setDeleting] = useState<StatusComponent | null>(null)

  const clear = useAction((id: number) => api<void>(`/api/v1/components/${id}/clear_status`, { method: 'DELETE' }), {
    invalidate: [keys.components],
    success: '已清除手动状态，恢复由探测派生',
  })
  const remove = useAction((id: number) => api<void>(`/api/v1/components/${id}`, { method: 'DELETE' }), { invalidate: [keys.components], success: '组件已删除' })

  const list = [...(components.data ?? [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0) || a.id - b.id)
  const nextOrder = list.length ? Math.max(...list.map((c) => c.order ?? 0)) + 1 : 0

  return (
    <div className="card card-flush">
      <div className="card-header">
        <div>
          <div className="card-title">组件</div>
          <div className="cell-sub">状态由手动覆盖、已发布事故或关联探测依次派生；“待确认”表示存在未经人工确认的异常，仅内部可见。</div>
        </div>
        {canWrite && (
          <Button variant="primary" size="sm" icon={<Plus />} onClick={() => setCreating(true)}>
            添加组件
          </Button>
        )}
      </div>
      {components.isPending ? (
        <LoadingBlock />
      ) : components.isError ? (
        <ErrorState error={components.error} onRetry={() => void components.refetch()} />
      ) : list.length === 0 ? (
        <EmptyState
          icon={<Boxes />}
          title="还没有组件"
          description="组件是用户在状态页上看到的服务单元，例如“网站”“订单服务”。关联探测后状态会自动更新。"
          action={
            canWrite && (
              <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
                添加组件
              </Button>
            )
          }
        />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>组件</th>
                <th>当前状态</th>
                <th>90 天可用率</th>
                <th aria-label="操作" />
              </tr>
            </thead>
            <tbody>
              {list.map((component) => (
                <tr key={component.id} className="sp-component-row">
                  <td style={{ minWidth: 220 }}>
                    <div className="cell-main">{component.name}</div>
                    {component.description && <div className="cell-sub">{component.description}</div>}
                    <ProbeChips ids={component.probes ?? []} probeById={probeById} />
                  </td>
                  <td>
                    <ComponentStatusPill status={component.status} />
                    {component.manual_override && <ManualMarker component={component} timeZone={timeZone} />}
                  </td>
                  <td className="sp-uptime-cell">{component.show_uptime ? <ComponentUptime id={component.id} timeZone={timeZone} /> : <span className="faint">公开页不展示</span>}</td>
                  <td className="num" style={{ width: 56 }}>
                    <ActionMenu
                      actions={[
                        { label: '编辑', icon: <Pencil />, onSelect: () => setEditing(component), hidden: !canWrite },
                        { label: '手动设置状态', icon: <ShieldAlert />, onSelect: () => setManual(component), hidden: !canWrite },
                        { label: '清除手动状态', icon: <Eraser />, onSelect: () => clear.mutate(component.id), hidden: !canWrite || !component.manual_override },
                        { label: '状态历史', icon: <History />, onSelect: () => setHistory(component) },
                        'sep',
                        { label: '删除组件', icon: <Trash2 />, danger: true, onSelect: () => setDeleting(component), hidden: !canWrite },
                      ]}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ComponentDialog open={creating || !!editing} onClose={() => (setCreating(false), setEditing(null))} pageId={pageId} component={editing} nextOrder={nextOrder} />
      <ManualStatusDialog component={manual} onClose={() => setManual(null)} />
      <HistoryDialog component={history} onClose={() => setHistory(null)} />
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => remove.mutateAsync(deleting!.id)}
        title="删除组件"
        description={deleting ? `删除“${deleting.name}”后，它将从状态页移除，历史记录也会一并删除。此操作不可撤销。` : undefined}
        confirmLabel="删除"
        danger
      />
    </div>
  )
}

function ProbeChips({ ids, probeById }: { ids: number[]; probeById: Map<number, Probe> }) {
  if (ids.length === 0) return <div className="sp-override">未关联探测 · 状态为未知</div>
  return (
    <div className="sp-probe-chips">
      {ids.map((id) => {
        const probe = probeById.get(id)
        return (
          <Link key={id} to={`/app/probes/${id}`} className="tag-chip" title={probe?.archived_at ? '已归档' : undefined}>
            {probe ? probe.name : `探测 #${id}`}
          </Link>
        )
      })}
    </div>
  )
}

function ManualMarker({ component, timeZone }: { component: StatusComponent; timeZone: string }) {
  const expired = component.manual_status_until && new Date(component.manual_status_until).getTime() < Date.now()
  return (
    <div className="sp-override">
      <ShieldAlert size={12} aria-hidden />
      手动覆盖为 {componentStatusMeta(component.manual_status ?? 'operational').label}
      {component.manual_status_until ? `，${expired ? '已于' : '至'} ${formatDateTime(component.manual_status_until, timeZone)}${expired ? ' 到期' : ''}` : '，无到期时间'}
    </div>
  )
}

function ComponentUptime({ id, timeZone }: { id: number; timeZone: string }) {
  const uptime = useQuery({ queryKey: keys.componentSub(id, 'uptime'), queryFn: ({ signal }) => fetchers.componentUptime(id, { signal }), staleTime: 5 * 60_000 })
  if (uptime.isPending) return <div className="skeleton" style={{ height: 22 }} />
  if (uptime.isError) return <span className="faint">无法加载</span>
  return <UptimeBars bars={uptime.data.bars} timeZone={timeZone} />
}
