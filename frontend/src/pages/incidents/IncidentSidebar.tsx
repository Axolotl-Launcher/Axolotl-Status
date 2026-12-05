import { useQueries, useQuery } from '@tanstack/react-query'
import { CheckCircle2, Globe, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, errorMessage } from '../../api/client'
import { POLL, useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Episode, Incident, IncidentRoleName, IncidentTask, PublicComponentStatus, Severity } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog, Dialog } from '../../components/Dialog'
import { ComponentStatusPill, Pill, SeverityBadge, StagePill } from '../../components/StatusPill'
import { formatDateTime } from '../../lib/format'
import { COMPONENT_STATUS, SETTABLE_COMPONENT_STATUSES, SEVERITIES, SEVERITY } from '../../lib/status'
import { useUserOptions } from './useUserNames'

const ROLE_NAMES: Record<IncidentRoleName, string> = { commander: '指挥官', comms: '对外沟通', ops: '处置' }

interface SidebarProps {
  incident: Incident
  canWrite: boolean
  userName: (id: number | null) => string
}

export function IncidentSidebar({ incident, canWrite, userName }: SidebarProps) {
  const [confirm, setConfirm] = useState<'publish' | 'resolve' | null>(null)
  const id = incident.id

  const patch = useAction((body: Record<string, unknown>) => api<Incident>(`/api/v1/incidents/${id}`, { method: 'PATCH', body }), {
    invalidate: [keys.incidents],
    success: '已更新',
  })
  const publish = useAction(() => api<Incident>(`/api/v1/incidents/${id}/publish`, { method: 'POST' }), {
    invalidate: [keys.incidents],
    success: '事故已发布',
    toastError: false,
  })
  const resolve = useAction(() => api<Incident>(`/api/v1/incidents/${id}/resolve`, { method: 'POST' }), {
    invalidate: [keys.incidents, keys.statusBar],
    success: '事故已结案',
    toastError: false,
  })

  const resolved = incident.resolved_at !== null

  return (
    <aside className="card side-panel incident-side">
      {canWrite && (!incident.is_public || !resolved) && (
        <div className="side-section row">
          {!incident.is_public && (
            <Button variant="primary" icon={<Globe />} onClick={() => setConfirm('publish')} style={{ flex: 1 }}>
              发布
            </Button>
          )}
          {!resolved && (
            <Button icon={<CheckCircle2 />} onClick={() => setConfirm('resolve')} style={{ flex: 1 }}>
              结案
            </Button>
          )}
        </div>
      )}
      <div className="side-section">
        <div className="section-label">属性</div>
        <div className="side-row">
          <span>严重级别</span>
          {canWrite ? (
            <select
              className="select"
              aria-label="严重级别"
              style={{ height: 30 }}
              value={incident.severity}
              onChange={(e) => patch.mutate({ severity: e.target.value as Severity })}
            >
              {SEVERITIES.map((item) => (
                <option key={item} value={item}>
                  {SEVERITY[item].label}
                </option>
              ))}
            </select>
          ) : (
            <span>
              <SeverityBadge severity={incident.severity} />
            </span>
          )}
        </div>
        <div className="side-row">
          <span>阶段</span>
          <span>
            <StagePill stage={incident.stage} />
          </span>
        </div>
        <div className="side-row">
          <span>公开</span>
          <span>{incident.is_public ? <Pill tone="brand">已发布 · {formatDateTime(incident.published_at)}</Pill> : <Pill tone="neutral">草稿</Pill>}</span>
        </div>
        <div className="side-row">
          <span>开始</span>
          <span className="tabular">{formatDateTime(incident.started_at)}</span>
        </div>
        <div className="side-row">
          <span>检测</span>
          <span className="tabular">{formatDateTime(incident.detected_at)}</span>
        </div>
        <div className="side-row">
          <span>解决</span>
          <span className="tabular">{formatDateTime(incident.resolved_at)}</span>
        </div>
      </div>
      <RolesSection incidentId={id} canWrite={canWrite} userName={userName} />
      <ComponentsSection incident={incident} canWrite={canWrite} />
      <EpisodesSection incident={incident} canWrite={canWrite} />
      <TasksSection incidentId={id} canWrite={canWrite} />

      <ConfirmDialog
        open={confirm === 'publish'}
        onClose={() => setConfirm(null)}
        onConfirm={() => publish.mutateAsync()}
        title="发布事故？"
        description="发布后，事故及其更新会出现在公开状态页，关联组件的状态也会对外显示，并通知该事故组件的订阅者。发布无法撤回。"
        confirmLabel="发布"
      />
      <ConfirmDialog
        open={confirm === 'resolve'}
        onClose={() => setConfirm(null)}
        onConfirm={() => resolve.mutateAsync()}
        title="结案事故？"
        description="结案会把阶段设为“已解决”，并释放关联组件的状态，组件会回到由探测推导的状态。"
        confirmLabel="结案"
      />
    </aside>
  )
}

function RolesSection({ incidentId, canWrite, userName }: { incidentId: number; canWrite: boolean; userName: (id: number | null) => string }) {
  const roles = useQuery({ queryKey: keys.incidentSub(incidentId, 'roles'), queryFn: ({ signal }) => fetchers.incidentRoles(incidentId, { signal }) })
  const { canList, users } = useUserOptions()
  const [adding, setAdding] = useState(false)
  const [role, setRole] = useState<IncidentRoleName>('commander')
  const [userId, setUserId] = useState('')

  const add = useAction(
    () => api(`/api/v1/incidents/${incidentId}/roles`, { method: 'POST', body: { role, user_id: Number(userId) } }),
    {
      invalidate: [keys.incidentSub(incidentId, 'roles')],
      success: '已指派',
      onSuccess: () => {
        setAdding(false)
        setUserId('')
      },
    },
  )

  const list = roles.data ?? []
  return (
    <div className="side-section">
      <div className="row row-between" style={{ marginBottom: 10 }}>
        <span className="section-label" style={{ margin: 0 }}>
          负责人
        </span>
        {canWrite && !adding && <Button size="sm" variant="ghost" icon={<Plus />} aria-label="指派负责人" iconOnly onClick={() => setAdding(true)} />}
      </div>
      {list.length === 0 && !adding && <span className="faint" style={{ fontSize: 13 }}>未指派</span>}
      <ul className="side-list">
        {list.map((item) => (
          <li key={`${item.role}-${item.user_id}`} className="side-row">
            <span>{ROLE_NAMES[item.role] ?? item.role}</span>
            <span className="row">
              <span className="avatar" style={{ width: 22, height: 22, fontSize: 11 }}>
                {userName(item.user_id).startsWith('#') ? '?' : userName(item.user_id).slice(0, 1).toUpperCase()}
              </span>
              {userName(item.user_id)}
            </span>
          </li>
        ))}
      </ul>
      {adding && (
        <form
          className="stack stack-sm"
          style={{ marginTop: 8 }}
          onSubmit={(event) => {
            event.preventDefault()
            if (userId) add.mutate()
          }}
        >
          <select className="select" aria-label="角色" value={role} onChange={(e) => setRole(e.target.value as IncidentRoleName)}>
            {(Object.keys(ROLE_NAMES) as IncidentRoleName[]).map((item) => (
              <option key={item} value={item}>
                {ROLE_NAMES[item]}
              </option>
            ))}
          </select>
          {canList ? (
            <select className="select" aria-label="用户" value={userId} onChange={(e) => setUserId(e.target.value)}>
              <option value="">选择用户…</option>
              {users.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.username}
                </option>
              ))}
            </select>
          ) : (
            <input className="input" type="number" min={1} aria-label="用户 ID" placeholder="用户 ID" value={userId} onChange={(e) => setUserId(e.target.value)} />
          )}
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <Button size="sm" onClick={() => setAdding(false)}>
              取消
            </Button>
            <Button size="sm" type="submit" variant="primary" loading={add.isPending} disabled={!userId}>
              指派
            </Button>
          </div>
        </form>
      )}
    </div>
  )
}

function ComponentsSection({ incident, canWrite }: { incident: Incident; canWrite: boolean }) {
  const [editing, setEditing] = useState(false)
  return (
    <div className="side-section">
      <div className="row row-between" style={{ marginBottom: 10 }}>
        <span className="section-label" style={{ margin: 0 }}>
          受影响组件
        </span>
        {canWrite && <Button size="sm" variant="ghost" icon={<Pencil />} aria-label="编辑受影响组件" iconOnly onClick={() => setEditing(true)} />}
      </div>
      {incident.components.length === 0 ? (
        <span className="faint" style={{ fontSize: 13 }}>
          未关联组件
        </span>
      ) : (
        <ul className="side-list">
          {incident.components.map((item) => (
            <li key={item.component_id} className="side-item">
              <span className="truncate">{item.name}</span>
              <ComponentStatusPill status={item.status} />
            </li>
          ))}
        </ul>
      )}
      {!incident.is_public && incident.components.length > 0 && (
        <p className="field-hint" style={{ marginTop: 8 }}>
          事故发布前，组件状态不会影响公开状态页。
        </p>
      )}
      {canWrite && <ComponentsDialog open={editing} onClose={() => setEditing(false)} incident={incident} />}
    </div>
  )
}

function ComponentsDialog({ open, onClose, incident }: { open: boolean; onClose: () => void; incident: Incident }) {
  const components = useQuery({ queryKey: [...keys.components, 'all'], queryFn: ({ signal }) => fetchers.allComponents({ signal }), enabled: open })
  const [selected, setSelected] = useState<Record<number, PublicComponentStatus>>({})
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (open) {
      setSelected(Object.fromEntries(incident.components.map((item) => [item.component_id, item.status])))
      setError(null)
    }
  }, [open, incident.components])

  const save = useAction(
    () =>
      api<Incident>(`/api/v1/incidents/${incident.id}/components`, {
        method: 'PUT',
        body: { components: Object.entries(selected).map(([componentId, status]) => ({ component_id: Number(componentId), status })) },
      }),
    { invalidate: [keys.incidents], success: '受影响组件已更新', toastError: false, onSuccess: onClose },
  )

  const toggle = (componentId: number) =>
    setSelected((prev) => {
      const next = { ...prev }
      if (componentId in next) delete next[componentId]
      else next[componentId] = 'degraded_performance'
      return next
    })

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="受影响组件"
      description="勾选受影响的组件并设置状态。保存会替换现有关联。"
      onSubmit={async () => {
        setError(null)
        try {
          await save.mutateAsync()
        } catch (err) {
          setError(errorMessage(err))
        }
      }}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            保存
          </Button>
        </>
      }
    >
      {error && <div className="form-error">{error}</div>}
      {components.isPending ? (
        <span className="field-hint">加载组件…</span>
      ) : (components.data ?? []).length === 0 ? (
        <span className="field-hint">还没有状态页组件，请先在状态页中创建。</span>
      ) : (
        <ul className="component-pick">
          {(components.data ?? []).map((component) => {
            const checked = component.id in selected
            return (
              <li key={component.id}>
                <label className="checkbox" style={{ flex: 1, minWidth: 0 }}>
                  <input type="checkbox" checked={checked} onChange={() => toggle(component.id)} />
                  <span className="truncate">{component.name}</span>
                </label>
                <select
                  className="select"
                  aria-label={`${component.name} 状态`}
                  style={{ width: 150, height: 30 }}
                  disabled={!checked}
                  value={selected[component.id] ?? 'degraded_performance'}
                  onChange={(e) => setSelected((prev) => ({ ...prev, [component.id]: e.target.value as PublicComponentStatus }))}
                >
                  {SETTABLE_COMPONENT_STATUSES.map((item) => (
                    <option key={item} value={item}>
                      {COMPONENT_STATUS[item].label}
                    </option>
                  ))}
                </select>
              </li>
            )
          })}
        </ul>
      )}
    </Dialog>
  )
}

function EpisodesSection({ incident, canWrite }: { incident: Incident; canWrite: boolean }) {
  const [adding, setAdding] = useState(false)
  const [episodeId, setEpisodeId] = useState('')
  const linked = useQueries({
    queries: incident.episodes.map((episodeId) => ({
      queryKey: [...keys.episodes, episodeId],
      queryFn: ({ signal }: { signal: AbortSignal }) => api<Episode>(`/api/v1/episodes/${episodeId}`, { signal }),
      refetchInterval: POLL.episodes,
    })),
  })
  const openEpisodes = useQuery({
    queryKey: keys.episodeList({ state: 'open', page_size: 100 }),
    queryFn: ({ signal }) => fetchers.episodes({ state: 'open', page_size: 100 }, { signal }),
    enabled: adding,
  })
  // Episodes of external probes cannot be linked to incidents (the API rejects them).
  const candidates = (openEpisodes.data?.results ?? []).filter((item) => !item.probe_external && !incident.episodes.includes(item.id))

  const add = useAction(
    () => api<Incident>(`/api/v1/incidents/${incident.id}/episodes`, { method: 'POST', body: { episode_ids: [Number(episodeId)] } }),
    {
      invalidate: [keys.incidents, keys.episodes],
      success: '已关联 Episode',
      onSuccess: () => {
        setAdding(false)
        setEpisodeId('')
      },
    },
  )
  const remove = useAction(
    (episode: number) => api(`/api/v1/incidents/${incident.id}/episodes`, { method: 'DELETE', query: { episode_id: episode } }),
    { invalidate: [keys.incidents, keys.episodes], success: '已解除关联' },
  )

  return (
    <div className="side-section">
      <div className="row row-between" style={{ marginBottom: 10 }}>
        <span className="section-label" style={{ margin: 0 }}>
          关联 Episodes · {incident.episodes.length}
        </span>
        {canWrite && !adding && <Button size="sm" variant="ghost" icon={<Plus />} aria-label="关联 Episode" iconOnly onClick={() => setAdding(true)} />}
      </div>
      {incident.episodes.length === 0 && !adding && (
        <span className="faint" style={{ fontSize: 13 }}>
          未关联
        </span>
      )}
      <ul className="side-list">
        {incident.episodes.map((episodeId, index) => {
          const episode = linked[index]?.data
          return (
            <li key={episodeId} className="side-item">
              <span className="truncate" style={{ minWidth: 0 }}>
                {episode ? (
                  <Link to={`/app/episodes?probe_id=${episode.probe}`}>
                    #{episodeId} {episode.probe_name}
                  </Link>
                ) : (
                  `#${episodeId}`
                )}
              </span>
              <span className="row" style={{ gap: 4 }}>
                {episode && (episode.state === 'open' ? <Pill tone="danger">进行中</Pill> : <Pill tone="neutral">已结束</Pill>)}
                {canWrite && (
                  <Button size="sm" variant="ghost" iconOnly icon={<X />} aria-label={`解除关联 Episode #${episodeId}`} onClick={() => remove.mutate(episodeId)} />
                )}
              </span>
            </li>
          )
        })}
      </ul>
      {adding && (
        <form
          className="stack stack-sm"
          style={{ marginTop: 8 }}
          onSubmit={(event) => {
            event.preventDefault()
            if (episodeId) add.mutate()
          }}
        >
          <select className="select" aria-label="选择进行中的 Episode" value={episodeId} onChange={(e) => setEpisodeId(e.target.value)}>
            <option value="">{openEpisodes.isPending ? '加载中…' : candidates.length ? '选择进行中的 Episode…' : '没有可关联的进行中 Episode'}</option>
            {candidates.map((item) => (
              <option key={item.id} value={item.id}>
                #{item.id} {item.probe_name}
              </option>
            ))}
          </select>
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <Button size="sm" onClick={() => setAdding(false)}>
              取消
            </Button>
            <Button size="sm" type="submit" variant="primary" loading={add.isPending} disabled={!episodeId}>
              关联
            </Button>
          </div>
        </form>
      )}
    </div>
  )
}

function TasksSection({ incidentId, canWrite }: { incidentId: number; canWrite: boolean }) {
  const tasks = useQuery({ queryKey: keys.incidentSub(incidentId, 'tasks'), queryFn: ({ signal }) => fetchers.incidentTasks(incidentId, { signal }) })
  const [title, setTitle] = useState('')
  const invalidate = [keys.incidentSub(incidentId, 'tasks')]

  const add = useAction(() => api<IncidentTask[]>(`/api/v1/incidents/${incidentId}/tasks`, { method: 'POST', body: { title: title.trim() } }), {
    invalidate,
    onSuccess: () => setTitle(''),
  })
  const toggle = useAction(
    (task: IncidentTask) =>
      api<IncidentTask>(`/api/v1/incidents/${incidentId}/tasks/${task.id}`, {
        method: 'PATCH',
        body: task.status === 'done' ? { status: 'open', completed_at: null } : { status: 'done', completed_at: new Date().toISOString() },
      }),
    { invalidate },
  )
  const remove = useAction((task: IncidentTask) => api(`/api/v1/incidents/${incidentId}/tasks/${task.id}`, { method: 'DELETE' }), {
    invalidate,
    success: '任务已删除',
  })

  const list = tasks.data ?? []
  const done = list.filter((task) => task.status === 'done').length

  return (
    <div className="side-section">
      <div className="section-label">
        任务 · {done}/{list.length}
      </div>
      {list.length === 0 && <span className="faint" style={{ fontSize: 13 }}>暂无任务</span>}
      <ul className="task-list">
        {list.map((task) => {
          // Show the requested state while the PATCH is in flight.
          const done = (task.status === 'done') !== (toggle.isPending && toggle.variables?.id === task.id)
          return (
          <li key={task.id} className={done ? 'is-done' : ''}>
            <label className="checkbox" style={{ flex: 1, minWidth: 0 }}>
              <input type="checkbox" checked={done} disabled={!canWrite || toggle.isPending} onChange={() => toggle.mutate(task)} />
              <span className="task-title">{task.title}</span>
            </label>
            {canWrite && <Button size="sm" variant="ghost" iconOnly icon={<Trash2 />} aria-label={`删除任务 ${task.title}`} onClick={() => remove.mutate(task)} />}
          </li>
          )
        })}
      </ul>
      {canWrite && (
        <form
          className="row"
          style={{ marginTop: 8 }}
          onSubmit={(event) => {
            event.preventDefault()
            if (title.trim()) add.mutate()
          }}
        >
          <input className="input" style={{ height: 30 }} aria-label="新任务" placeholder="添加任务…" value={title} onChange={(e) => setTitle(e.target.value)} />
          <Button size="sm" type="submit" loading={add.isPending} disabled={!title.trim()}>
            添加
          </Button>
        </form>
      )}
    </div>
  )
}
