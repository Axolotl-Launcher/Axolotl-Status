import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { PublicComponentStatus, StatusComponent } from '../../api/types'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { ExternalBadge, ProbeStatusDot } from '../../components/StatusPill'
import { ComponentStatusPill } from '../../components/StatusPill'
import { LoadingBlock } from '../../components/States'
import { formatDateTime, fromLocalInput, toLocalInput } from '../../lib/format'
import { componentStatusMeta, probeDisplayState, SETTABLE_COMPONENT_STATUSES } from '../../lib/status'
import { fieldErrorsOf } from './PageForm'

export function useAllProbes() {
  return useQuery({ queryKey: [...keys.probes, 'all'], queryFn: ({ signal }) => fetchers.allProbes({ signal }), staleTime: 30_000 })
}

/** Searchable checkbox list of active probes. */
function ProbePicker({ value, onChange }: { value: number[]; onChange: (ids: number[]) => void }) {
  const probes = useAllProbes()
  const [q, setQ] = useState('')
  const selected = new Set(value)
  const list = (probes.data ?? []).filter((probe) => probe.name.toLowerCase().includes(q.trim().toLowerCase()))
  const toggle = (id: number) => onChange(selected.has(id) ? value.filter((item) => item !== id) : [...value, id])
  return (
    <div className="sp-picker">
      <div className="sp-picker-search search-input">
        <Search aria-hidden style={{ left: 17 }} />
        <input className="input" placeholder="搜索探测…" aria-label="搜索探测" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="sp-picker-list" role="group" aria-label="关联探测">
        {probes.isPending ? (
          <LoadingBlock />
        ) : list.length === 0 ? (
          <div className="faint" style={{ padding: 12, fontSize: 13 }}>
            没有匹配的探测
          </div>
        ) : (
          list.map((probe) => (
            <label key={probe.id} className="sp-picker-item">
              <input type="checkbox" checked={selected.has(probe.id)} onChange={() => toggle(probe.id)} />
              <ProbeStatusDot state={probeDisplayState(probe)} />
              <span className="truncate">{probe.name}</span>
              {probe.external && <ExternalBadge compact />}
            </label>
          ))
        )}
      </div>
      <div className="sp-picker-footer">已选 {value.length} 个探测 · 组件状态由所选探测派生；不选则状态为“未知”</div>
    </div>
  )
}

interface ComponentForm {
  name: string
  description: string
  order: number
  show_uptime: boolean
  probes: number[]
}

export function ComponentDialog({ open, onClose, pageId, component, nextOrder }: { open: boolean; onClose: () => void; pageId: number; component: StatusComponent | null; nextOrder: number }) {
  const [form, setForm] = useState<ComponentForm>({ name: '', description: '', order: 0, show_uptime: true, probes: [] })

  useEffect(() => {
    if (!open) return
    setForm(
      component
        ? { name: component.name, description: component.description ?? '', order: component.order ?? 0, show_uptime: component.show_uptime ?? true, probes: component.probes ?? [] }
        : { name: '', description: '', order: nextOrder, show_uptime: true, probes: [] },
    )
  }, [open, component, nextOrder])

  const save = useAction(
    (body: ComponentForm) =>
      component
        ? api<StatusComponent>(`/api/v1/components/${component.id}`, { method: 'PATCH', body })
        : api<StatusComponent>('/api/v1/components', { method: 'POST', body: { ...body, page: pageId } }),
    {
      invalidate: [keys.components],
      success: component ? '组件已更新' : '组件已添加',
      toastError: false,
      onSuccess: () => close(),
    },
  )
  const errors = fieldErrorsOf(save.error)
  const set = <K extends keyof ComponentForm>(key: K, value: ComponentForm[K]) => setForm((prev) => ({ ...prev, [key]: value }))

  function close() {
    save.reset()
    onClose()
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      size="lg"
      title={component ? `编辑组件：${component.name}` : '添加组件'}
      onSubmit={() => save.mutate(form)}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            保存
          </Button>
        </>
      }
    >
      {save.isError && Object.keys(errors).length === 0 && <div className="form-error">{errorMessage(save.error)}</div>}
      <div className="form-grid">
        <Field label="名称" htmlFor="comp-name" required error={errors.name}>
          <input id="comp-name" className="input" required value={form.name} onChange={(e) => set('name', e.target.value)} aria-invalid={!!errors.name || undefined} />
        </Field>
        <Field label="排序" htmlFor="comp-order" error={errors.order} hint="数字越小越靠前">
          <input id="comp-order" className="input" type="number" min={0} value={form.order} onChange={(e) => set('order', Number(e.target.value))} />
        </Field>
        <Field label="描述" htmlFor="comp-desc" className="span-2" error={errors.description}>
          <input id="comp-desc" className="input" value={form.description} onChange={(e) => set('description', e.target.value)} />
        </Field>
        <div className="span-2">
          <label className="checkbox">
            <input type="checkbox" checked={form.show_uptime} onChange={(e) => set('show_uptime', e.target.checked)} />
            在公开页显示 90 天可用率条形图
          </label>
        </div>
        <Field label="关联探测" className="span-2" error={errors.probes}>
          <ProbePicker value={form.probes} onChange={(ids) => set('probes', ids)} />
        </Field>
      </div>
    </Dialog>
  )
}

export function ManualStatusDialog({ component, onClose }: { component: StatusComponent | null; onClose: () => void }) {
  const [status, setStatus] = useState<PublicComponentStatus>('degraded_performance')
  const [note, setNote] = useState('')
  const [until, setUntil] = useState('')

  useEffect(() => {
    if (!component) return
    setStatus(component.manual_override && component.manual_status ? component.manual_status : 'degraded_performance')
    setNote('')
    setUntil(component.manual_override ? toLocalInput(component.manual_status_until) : '')
  }, [component])

  const save = useAction(
    () => api<void>(`/api/v1/components/${component!.id}/status`, { method: 'POST', body: { status, note, until: fromLocalInput(until) } }),
    { invalidate: [keys.components], success: '已设置手动状态', toastError: false, onSuccess: () => close() },
  )

  function close() {
    save.reset()
    onClose()
  }

  return (
    <Dialog
      open={!!component}
      onClose={close}
      title="手动设置组件状态"
      description={component ? `覆盖“${component.name}”的派生状态。到期后自动恢复由探测派生。` : undefined}
      onSubmit={() => save.mutate()}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            设置
          </Button>
        </>
      }
    >
      {save.isError && <div className="form-error">{errorMessage(save.error)}</div>}
      <Field label="状态" htmlFor="manual-status" required>
        <select id="manual-status" className="select" value={status} onChange={(e) => setStatus(e.target.value as PublicComponentStatus)}>
          {SETTABLE_COMPONENT_STATUSES.map((value) => (
            <option key={value} value={value}>
              {componentStatusMeta(value).label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="备注" htmlFor="manual-note" hint="记录在状态历史中，不会显示在公开页">
        <input id="manual-note" className="input" maxLength={255} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Field label="到期时间" htmlFor="manual-until" hint="留空表示一直保持，直到手动清除">
        <input id="manual-until" className="input" type="datetime-local" value={until} onChange={(e) => setUntil(e.target.value)} />
      </Field>
    </Dialog>
  )
}

const SOURCE_LABEL: Record<string, string> = {
  manual: '手动',
  incident: '事故',
  episode: 'Episode',
  system: '系统派生',
}

export function HistoryDialog({ component, onClose }: { component: StatusComponent | null; onClose: () => void }) {
  const history = useQuery({
    queryKey: keys.componentSub(component?.id ?? 0, 'history'),
    queryFn: ({ signal }) => fetchers.componentHistory(component!.id, { signal }),
    enabled: !!component,
  })
  const rows = useMemo(() => history.data ?? [], [history.data])
  return (
    <Dialog open={!!component} onClose={onClose} size="lg" title={component ? `状态历史：${component.name}` : '状态历史'} description="最近 200 条状态变化，按时间倒序。">
      {history.isPending ? (
        <LoadingBlock />
      ) : history.isError ? (
        <div className="form-error">{errorMessage(history.error)}</div>
      ) : rows.length === 0 ? (
        <div className="muted" style={{ fontSize: 13 }}>
          还没有状态记录。快照生成后会开始记录。
        </div>
      ) : (
        <ul className="sp-history">
          {rows.map((row) => (
            <li key={row.id}>
              <div>
                <ComponentStatusPill status={row.status} />
              </div>
              <div style={{ minWidth: 0 }}>
                <div className="tabular">
                  {formatDateTime(row.started_at)} → {row.ended_at ? formatDateTime(row.ended_at) : <span className="muted">至今</span>}
                </div>
                <div className="cell-sub">
                  来源：{SOURCE_LABEL[row.source] ?? row.source}
                  {row.episode_id ? ` · Episode #${row.episode_id}` : ''}
                  {row.note ? ` · ${row.note}` : ''}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  )
}
