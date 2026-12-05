import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Pencil, Send } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, ApiError } from '../../api/client'
import { POLL, useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Incident, IncidentUpdate, Stage } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Breadcrumb, Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { Field } from '../../components/Field'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { Pill, SeverityBadge, StagePill } from '../../components/StatusPill'
import { TimeAgo } from '../../components/TimeAgo'
import { formatDateTime } from '../../lib/format'
import { STAGE, STAGES } from '../../lib/status'
import { IncidentSidebar } from './IncidentSidebar'
import { useUserNames } from './useUserNames'

export function IncidentDetailPage() {
  const id = Number(useParams().id)
  const incident = useQuery({
    queryKey: keys.incident(id),
    queryFn: ({ signal }) => fetchers.incident(id, { signal }),
    refetchInterval: POLL.incident,
    enabled: Number.isFinite(id),
  })

  const title = incident.data?.title ?? `事故 #${id}`

  return (
    <>
      <Topbar title={<Breadcrumb items={[{ label: '事故', to: '/app/incidents' }, { label: title }]} />} />
      <div className="content">
        {incident.isPending ? (
          <div className="card">
            <LoadingBlock />
          </div>
        ) : incident.isError && !incident.data ? (
          <div className="card">
            {incident.error instanceof ApiError && incident.error.code === 'not_found' ? (
              <EmptyState
                title="事故不存在"
                description="它可能已被删除，或链接有误。"
                action={
                  <Link to="/app/incidents" className="btn">
                    <ArrowLeft size={15} />
                    返回事故列表
                  </Link>
                }
              />
            ) : (
              <ErrorState error={incident.error} onRetry={() => incident.refetch()} />
            )}
          </div>
        ) : (
          <IncidentBody incident={incident.data} />
        )}
      </div>
    </>
  )
}

function IncidentBody({ incident }: { incident: Incident }) {
  const { can } = useAuth()
  const canWrite = can('incident:write')
  const userName = useUserNames()
  const updates = useQuery({
    queryKey: keys.incidentSub(incident.id, 'updates'),
    queryFn: ({ signal }) => fetchers.incidentUpdates(incident.id, { signal }),
    refetchInterval: POLL.incident,
  })
  // Newest first, matching the composer placed above the timeline.
  const timeline = [...(updates.data ?? [])].reverse()
  const resolved = incident.resolved_at !== null

  return (
    <div className="detail-layout">
      <div className="stack stack-lg">
        <HeaderCard incident={incident} canWrite={canWrite} />
        {canWrite && !resolved && <UpdateComposer incident={incident} />}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">时间线</h2>
            <span className="faint" style={{ fontSize: 12.5 }}>
              {timeline.length} 条更新
            </span>
          </div>
          <div className="card-body">
            {updates.isPending ? (
              <LoadingBlock />
            ) : updates.isError ? (
              <ErrorState error={updates.error} onRetry={() => updates.refetch()} />
            ) : timeline.length === 0 ? (
              <EmptyState title="还没有更新" description="发布第一条更新，说明正在排查的情况。" />
            ) : (
              <Timeline updates={timeline} userName={userName} />
            )}
          </div>
        </div>
        {(resolved || incident.postmortem) && <PostmortemCard incident={incident} canWrite={canWrite} />}
      </div>
      <IncidentSidebar incident={incident} canWrite={canWrite} userName={userName} />
    </div>
  )
}

function HeaderCard({ incident, canWrite }: { incident: Incident; canWrite: boolean }) {
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(incident.title)
  const [summary, setSummary] = useState(incident.summary ?? '')
  const [impact, setImpact] = useState(incident.impact ?? '')

  const save = useAction(
    (body: Partial<Incident>) => api<Incident>(`/api/v1/incidents/${incident.id}`, { method: 'PATCH', body }),
    { invalidate: [keys.incidents], success: '已保存', onSuccess: () => setEditing(false) },
  )

  const startEdit = () => {
    setTitle(incident.title)
    setSummary(incident.summary ?? '')
    setImpact(incident.impact ?? '')
    setEditing(true)
  }

  if (editing) {
    return (
      <form
        className="card card-body stack"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate({ title: title.trim(), summary, impact })
        }}
      >
        <Field label="标题" htmlFor="inc-edit-title" required>
          <input id="inc-edit-title" className="input" value={title} autoFocus onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label="摘要" htmlFor="inc-edit-summary">
          <textarea id="inc-edit-summary" className="textarea" value={summary} onChange={(e) => setSummary(e.target.value)} />
        </Field>
        <Field label="影响" htmlFor="inc-edit-impact">
          <textarea id="inc-edit-impact" className="textarea" style={{ minHeight: 64 }} value={impact} onChange={(e) => setImpact(e.target.value)} />
        </Field>
        <div className="form-actions">
          <Button onClick={() => setEditing(false)}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!title.trim()}>
            保存
          </Button>
        </div>
      </form>
    )
  }

  return (
    <div className="card card-body incident-header">
      <div className="row row-between" style={{ alignItems: 'flex-start' }}>
        <div className="stack stack-sm" style={{ minWidth: 0 }}>
          <div className="row row-wrap">
            <SeverityBadge severity={incident.severity} />
            <StagePill stage={incident.stage} />
            {incident.is_public ? <Pill tone="brand">已发布</Pill> : <Pill tone="neutral">草稿 · 未公开</Pill>}
          </div>
          <h1 className="page-title incident-title">{incident.title}</h1>
        </div>
        {canWrite && (
          <Button size="sm" icon={<Pencil />} onClick={startEdit}>
            编辑
          </Button>
        )}
      </div>
      {incident.summary ? <p className="incident-text">{incident.summary}</p> : <p className="incident-text faint">没有摘要。</p>}
      {incident.impact && (
        <div className="incident-impact">
          <span className="section-label">影响</span>
          <p className="incident-text">{incident.impact}</p>
        </div>
      )}
    </div>
  )
}

function UpdateComposer({ incident }: { incident: Incident }) {
  const [stage, setStage] = useState<Stage>(incident.stage ?? 'investigating')
  const [message, setMessage] = useState('')
  const [notify, setNotify] = useState(false)

  // Follow the incident's stage when it changes elsewhere (another editor, resolve).
  useEffect(() => setStage(incident.stage ?? 'investigating'), [incident.stage])

  const post = useAction(
    () =>
      api<IncidentUpdate[]>(`/api/v1/incidents/${incident.id}/updates`, {
        method: 'POST',
        body: { stage, message: message.trim(), notify_subscribers: notify && incident.is_public },
      }),
    {
      invalidate: [keys.incidents, keys.statusBar],
      success: stage === 'resolved' ? '更新已发布，事故已标记为已解决' : '更新已发布',
      onSuccess: () => {
        setMessage('')
        setNotify(false)
      },
    },
  )

  return (
    <form
      className="card composer"
      onSubmit={(event) => {
        event.preventDefault()
        if (message.trim()) post.mutate()
      }}
    >
      <label htmlFor="inc-update-msg" className="visually-hidden">
        更新内容
      </label>
      <textarea
        id="inc-update-msg"
        className="composer-input"
        placeholder="写一条更新…（会出现在时间线，已发布事故也会显示在公开状态页）"
        value={message}
        onChange={(e) => setMessage(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && message.trim()) post.mutate()
        }}
      />
      <div className="composer-bar">
        <label className="visually-hidden" htmlFor="inc-update-stage">
          阶段
        </label>
        <select id="inc-update-stage" className="select" style={{ width: 'auto', height: 30 }} value={stage} onChange={(e) => setStage(e.target.value as Stage)}>
          {STAGES.map((item) => (
            <option key={item} value={item}>
              阶段：{STAGE[item].label}
            </option>
          ))}
        </select>
        <label className="checkbox" title={incident.is_public ? undefined : '事故尚未发布，不会通知订阅者'}>
          <input type="checkbox" checked={notify && incident.is_public} disabled={!incident.is_public} onChange={(e) => setNotify(e.target.checked)} />
          通知订阅者
        </label>
        {!incident.is_public && <span className="field-hint">草稿事故不会通知订阅者</span>}
        <span className="spacer" />
        <Button type="submit" variant="primary" size="sm" icon={<Send />} loading={post.isPending} disabled={!message.trim()}>
          发布更新
        </Button>
      </div>
    </form>
  )
}

function Timeline({ updates, userName }: { updates: IncidentUpdate[]; userName: (id: number | null) => string }) {
  return (
    <ol className="timeline">
      {updates.map((update) => (
        <li key={update.id} className="timeline-item">
          <span className="timeline-dot" style={{ background: STAGE[update.stage].color }} aria-hidden />
          <div>
            <div className="timeline-head">
              <StagePill stage={update.stage} />
              <span className="muted" title={formatDateTime(update.created_at, undefined, true)}>
                {formatDateTime(update.created_at)}
              </span>
              <span className="faint">
                · <TimeAgo value={update.created_at} />
              </span>
              {update.created_by !== null && <span className="faint">· {userName(update.created_by)}</span>}
            </div>
            <div className="timeline-body">{update.message}</div>
          </div>
        </li>
      ))}
    </ol>
  )
}

function PostmortemCard({ incident, canWrite }: { incident: Incident; canWrite: boolean }) {
  const [value, setValue] = useState(incident.postmortem ?? '')
  const [dirty, setDirty] = useState(false)

  useEffect(() => {
    if (!dirty) setValue(incident.postmortem ?? '')
  }, [incident.postmortem, dirty])

  const save = useAction(() => api<Incident>(`/api/v1/incidents/${incident.id}/postmortem`, { method: 'PATCH', body: { postmortem: value } }), {
    invalidate: [keys.incident(incident.id)],
    success: '复盘已保存',
    onSuccess: () => setDirty(false),
  })

  return (
    <div className="card">
      <div className="card-header">
        <h2 className="card-title">复盘</h2>
        {canWrite && (
          <Button size="sm" variant="primary" loading={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>
            保存复盘
          </Button>
        )}
      </div>
      <div className="card-body">
        {canWrite ? (
          <textarea
            className="textarea"
            style={{ minHeight: 160 }}
            aria-label="复盘内容"
            placeholder="根因、时间线、改进项（纯文本）"
            value={value}
            onChange={(e) => {
              setValue(e.target.value)
              setDirty(true)
            }}
          />
        ) : incident.postmortem ? (
          <div className="incident-text" style={{ whiteSpace: 'pre-wrap' }}>
            {incident.postmortem}
          </div>
        ) : (
          <span className="faint">尚未填写复盘。</span>
        )}
      </div>
    </div>
  )
}
