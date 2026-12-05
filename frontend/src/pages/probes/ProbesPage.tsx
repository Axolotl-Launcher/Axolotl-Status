import { useQuery } from '@tanstack/react-query'
import { Activity, Archive, Pause, Play, Plus, Search, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api } from '../../api/client'
import { listQueryDefaults, POLL, useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Probe } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { Pagination } from '../../components/Pagination'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { ExternalBadge, FlappingBadge, ProbeStatusDot, ProbeStatusPill, UnconfirmedBadge } from '../../components/StatusPill'
import { TimeAgo } from '../../components/TimeAgo'
import { PROBE_TYPE_LABEL, probeDisplayState } from '../../lib/status'
import { DomainExpiry, formatInterval, TagList } from './probeBits'

const PAGE_SIZE = 25

const ORDERINGS = [
  { value: 'name', label: '名称 A→Z' },
  { value: '-name', label: '名称 Z→A' },
  { value: 'status', label: '状态（故障优先）' },
  { value: '-last_heartbeat_at', label: '最近心跳' },
  { value: '-created_at', label: '最近创建' },
  { value: '-updated_at', label: '最近修改' },
]

export function ProbesPage() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const canWrite = can('probe:write')

  const q = params.get('q') ?? ''
  const filters = {
    q: q || undefined,
    status: params.get('status') || undefined,
    type: params.get('type') || undefined,
    tag: params.get('tag') || undefined,
    paused: params.get('paused') || undefined,
    include_archived: params.get('archived') === '1' ? true : undefined,
    ordering: params.get('ordering') || 'name',
  }
  const page = Number(params.get('page') ?? 1) || 1
  const query = { ...filters, page, page_size: PAGE_SIZE }

  const list = useQuery({
    queryKey: keys.probeList(query),
    queryFn: ({ signal }) => fetchers.probes(query, { signal }),
    refetchInterval: POLL.probes,
    ...listQueryDefaults,
  })
  const tags = useQuery({ queryKey: keys.tags, queryFn: ({ signal }) => fetchers.tags({ signal }), staleTime: 60_000 })

  // Search box keeps a local draft and writes ?q= after a short pause.
  const [draft, setDraft] = useState(q)
  const [syncedQ, setSyncedQ] = useState(q)
  if (q !== syncedQ) {
    // ?q= changed from outside (global search, back button): adopt it.
    setSyncedQ(q)
    setDraft(q)
  }
  useEffect(() => {
    if (draft === q) return
    const timer = setTimeout(() => update({ q: draft.trim() || null }), 300)
    return () => clearTimeout(timer)
  }, [draft]) // eslint-disable-line react-hooks/exhaustive-deps

  // Selection belongs to one query snapshot; changing filters or page clears it.
  const scope = JSON.stringify([filters, page])
  const [selection, setSelection] = useState<{ scope: string; ids: Set<number> }>({ scope, ids: new Set() })
  const selected = selection.scope === scope ? selection.ids : new Set<number>()
  const setSelected = (next: Set<number> | ((prev: Set<number>) => Set<number>)) =>
    setSelection((prev) => ({ scope, ids: typeof next === 'function' ? next(prev.scope === scope ? prev.ids : new Set()) : next }))
  const [confirmArchive, setConfirmArchive] = useState(false)

  function update(patch: Record<string, string | null>) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(patch)) {
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
    }
    if (!('page' in patch)) next.delete('page')
    setParams(next, { replace: true })
  }

  const bulk = useAction((vars: { action: 'pause' | 'resume' | 'archive'; ids: number[] }) => api<{ updated: number }>('/api/v1/probes/bulk', { method: 'POST', body: vars }), {
    invalidate: [keys.probes, keys.statusBar],
    success: (data) => `已更新 ${data.updated} 个探测`,
    onSuccess: () => setSelected(new Set()),
  })

  const rows = useMemo(() => list.data?.results ?? [], [list.data])
  const hasFilters = Boolean(filters.q || filters.status || filters.type || filters.tag || filters.paused || filters.include_archived)
  const allChecked = rows.length > 0 && rows.every((row) => selected.has(row.id))

  const toggleAll = () => setSelected(allChecked ? new Set() : new Set(rows.map((row) => row.id)))
  const toggle = (id: number) =>
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  return (
    <>
      <Topbar
        title="探测"
        actions={
          canWrite && (
            <Link className="btn btn-primary" to="/app/probes/new">
              <Plus />
              创建探测
            </Link>
          )
        }
      />
      <div className="content">
        <div className="card card-flush">
          <div className="toolbar">
            <div className="search-input" style={{ width: 220 }}>
              <Search aria-hidden />
              <input className="input" style={{ width: '100%' }} placeholder="按名称搜索" aria-label="按名称搜索" value={draft} onChange={(e) => setDraft(e.target.value)} />
            </div>
            <select className="select" aria-label="状态" value={filters.status ?? ''} onChange={(e) => update({ status: e.target.value })}>
              <option value="">全部状态</option>
              <option value="down">故障</option>
              <option value="pending">确认中</option>
              <option value="up">正常</option>
              <option value="maintenance">维护中</option>
            </select>
            <select className="select" aria-label="类型" value={filters.type ?? ''} onChange={(e) => update({ type: e.target.value })}>
              <option value="">全部类型</option>
              {Object.entries(PROBE_TYPE_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <select className="select" aria-label="标签" value={filters.tag ?? ''} onChange={(e) => update({ tag: e.target.value })}>
              <option value="">全部标签</option>
              {tags.data?.map((tag) => (
                <option key={tag.id} value={tag.name}>
                  {tag.name}
                </option>
              ))}
            </select>
            <select className="select" aria-label="运行状态" value={filters.paused ?? ''} onChange={(e) => update({ paused: e.target.value })}>
              <option value="">运行与暂停</option>
              <option value="false">仅运行中</option>
              <option value="true">仅已暂停</option>
            </select>
            <label className="checkbox" style={{ marginLeft: 4 }}>
              <input type="checkbox" checked={params.get('archived') === '1'} onChange={(e) => update({ archived: e.target.checked ? '1' : null })} />
              含已归档
            </label>
            <div className="grow" />
            <select className="select" aria-label="排序" value={filters.ordering} onChange={(e) => update({ ordering: e.target.value === 'name' ? null : e.target.value })}>
              {ORDERINGS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>

          {canWrite && selected.size > 0 && (
            <div className="bulk-bar">
              <span>
                已选择 <b className="tabular">{selected.size}</b> 项
              </span>
              <Button size="sm" icon={<Pause />} loading={bulk.isPending && bulk.variables?.action === 'pause'} onClick={() => bulk.mutate({ action: 'pause', ids: [...selected] })}>
                暂停
              </Button>
              <Button size="sm" icon={<Play />} loading={bulk.isPending && bulk.variables?.action === 'resume'} onClick={() => bulk.mutate({ action: 'resume', ids: [...selected] })}>
                恢复
              </Button>
              <Button size="sm" icon={<Archive />} onClick={() => setConfirmArchive(true)}>
                归档
              </Button>
              <div className="spacer" />
              <Button size="sm" variant="ghost" icon={<X />} onClick={() => setSelected(new Set())}>
                取消选择
              </Button>
            </div>
          )}

          {list.isPending ? (
            <LoadingBlock />
          ) : list.isError && !list.data ? (
            <ErrorState error={list.error} onRetry={() => list.refetch()} />
          ) : rows.length === 0 ? (
            hasFilters ? (
              <EmptyState
                icon={<Search />}
                title="没有符合条件的探测"
                description="调整或清除筛选条件后再试。"
                action={
                  <Button size="sm" onClick={() => setParams({}, { replace: true })}>
                    清除筛选
                  </Button>
                }
              />
            ) : (
              <EmptyState
                icon={<Activity />}
                title="还没有探测"
                description="探测会按设定的间隔检查服务，并在确认故障后生成 episode。"
                action={
                  canWrite && (
                    <Button variant="primary" icon={<Plus />} onClick={() => navigate('/app/probes/new')}>
                      创建第一个探测
                    </Button>
                  )
                }
              />
            )
          ) : (
            <>
              <div className="table-wrap">
                <table className="table probes-table">
                  <thead>
                    <tr>
                      {canWrite && (
                        <th className="col-check">
                          <input type="checkbox" aria-label="全选本页" checked={allChecked} onChange={toggleAll} />
                        </th>
                      )}
                      <th>名称</th>
                      <th style={{ width: 200 }}>状态</th>
                      <th className="num" style={{ width: 96 }}>
                        24h 可用率
                      </th>
                      <th style={{ width: 110 }}>最近心跳</th>
                      <th className="num" style={{ width: 64 }}>
                        间隔
                      </th>
                      <th style={{ width: 92 }}>域名到期</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((probe) => (
                      <ProbeRow key={probe.id} probe={probe} canWrite={canWrite} checked={selected.has(probe.id)} onToggle={() => toggle(probe.id)} onOpen={() => navigate(`/app/probes/${probe.id}`)} />
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination page={page} pageSize={PAGE_SIZE} total={list.data?.total ?? 0} onChange={(next) => update({ page: next > 1 ? String(next) : null })} />
            </>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmArchive}
        onClose={() => setConfirmArchive(false)}
        title={`归档 ${selected.size} 个探测？`}
        description="归档后探测停止运行并从默认列表隐藏，历史数据会保留，可通过「含已归档」筛选查看。"
        confirmLabel="归档"
        danger
        onConfirm={() => bulk.mutateAsync({ action: 'archive', ids: [...selected] })}
      />
    </>
  )
}

function ProbeRow({ probe, canWrite, checked, onToggle, onOpen }: { probe: Probe; canWrite: boolean; checked: boolean; onToggle: () => void; onOpen: () => void }) {
  const state = probeDisplayState(probe)
  const skipped = probe.runtime?.skipped_runs_total ?? 0
  return (
    <tr className="row-link" onClick={onOpen}>
      {canWrite && (
        <td className="col-check" onClick={(e) => e.stopPropagation()}>
          <input type="checkbox" aria-label={`选择 ${probe.name}`} checked={checked} onChange={onToggle} />
        </td>
      )}
      <td style={{ maxWidth: 0 }}>
        <div className="probe-name-cell">
          <ProbeStatusDot state={state} />
          <div style={{ minWidth: 0 }}>
            <Link to={`/app/probes/${probe.id}`} className="cell-main truncate probe-link" onClick={(e) => e.stopPropagation()}>
              {probe.name}
            </Link>
            <div className="probe-meta">
              <span>{PROBE_TYPE_LABEL[probe.type] ?? probe.type}</span>
              <TagList tags={probe.tags} />
              {skipped > 0 && (
                <span className="probe-skipped" title={probe.runtime.last_skip_reason ? `最近原因：${probe.runtime.last_skip_reason}` : undefined}>
                  跳过 {skipped} 次
                </span>
              )}
            </div>
          </div>
        </div>
      </td>
      <td>
        <div className="row row-wrap" style={{ gap: 4 }}>
          <ProbeStatusPill state={state} />
          {probe.open_episode?.unconfirmed && <UnconfirmedBadge />}
          {probe.open_episode?.flapping && <FlappingBadge />}
          {probe.external && <ExternalBadge compact />}
        </div>
      </td>
      <td className="num">{probe.availability && probe.availability.value !== null ? probe.availability.display : <span className="faint">—</span>}</td>
      <td className="field-hint">
        <TimeAgo value={probe.runtime?.last_heartbeat_at} />
      </td>
      <td className="num field-hint">{formatInterval(probe.interval)}</td>
      <td>
        <DomainExpiry days={probe.domain_expiry_days} />
      </td>
    </tr>
  )
}
