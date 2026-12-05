import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Episode, Incident, PublicComponentStatus, Severity } from '../../api/types'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Field, Segmented } from '../../components/Field'
import { COMPONENT_STATUS, SETTABLE_COMPONENT_STATUSES, SEVERITIES } from '../../lib/status'

type Mode = 'new' | 'existing'

/** Escalate an episode: create a new incident or attach it to an open one. */
export function EscalateDialog({ episode, onClose }: { episode: Episode | null; onClose: () => void }) {
  const navigate = useNavigate()
  const open = episode !== null
  const [mode, setMode] = useState<Mode>('new')
  const [title, setTitle] = useState('')
  const [severity, setSeverity] = useState<Severity>('Medium')
  const [summary, setSummary] = useState('')
  const [componentIds, setComponentIds] = useState<number[]>([])
  const [componentStatus, setComponentStatus] = useState<PublicComponentStatus>('degraded_performance')
  const [incidentId, setIncidentId] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (episode) {
      setMode('new')
      setTitle(`${episode.probe_name} 故障`)
      setSeverity('Medium')
      setSummary('')
      setComponentIds([])
      setComponentStatus('degraded_performance')
      setIncidentId('')
      setError(null)
    }
  }, [episode])

  const components = useQuery({ queryKey: [...keys.components, 'all'], queryFn: ({ signal }) => fetchers.allComponents({ signal }), enabled: open })
  const incidents = useQuery({
    queryKey: keys.incidentList({ page_size: 100 }),
    queryFn: ({ signal }) => fetchers.incidents({ page_size: 100 }, { signal }),
    enabled: open,
  })
  const openIncidents = (incidents.data?.results ?? []).filter((item) => item.resolved_at === null)

  const escalate = useAction(
    (body: Record<string, unknown>) => api<Incident>(`/api/v1/episodes/${episode!.id}/escalate`, { method: 'POST', body }),
    {
      invalidate: [keys.episodes, keys.incidents, keys.statusBar],
      success: '已升级为事故',
      toastError: false,
      onSuccess: (incident) => {
        onClose()
        navigate(`/app/incidents/${incident.id}`)
      },
    },
  )

  const submit = async () => {
    setError(null)
    const body: Record<string, unknown> =
      mode === 'existing'
        ? { incident_id: Number(incidentId), component_ids: componentIds, component_status: componentStatus }
        : { title: title.trim(), severity, summary, component_ids: componentIds, component_status: componentStatus }
    try {
      await escalate.mutateAsync(body)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const toggleComponent = (id: number) => setComponentIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
  const canSubmit = mode === 'existing' ? !!incidentId : !!title.trim()

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="升级为事故"
      description={episode ? `将 Episode #${episode.id}（${episode.probe_name}）关联到事故。` : undefined}
      size="lg"
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={escalate.isPending} disabled={!canSubmit}>
            {mode === 'new' ? '创建事故' : '关联到事故'}
          </Button>
        </>
      }
    >
      {error && <div className="form-error">{error}</div>}
      <Segmented<Mode>
        label="升级方式"
        value={mode}
        onChange={setMode}
        options={[
          { value: 'new', label: '新建事故' },
          { value: 'existing', label: '关联已有事故' },
        ]}
      />
      {mode === 'new' ? (
        <div className="form-grid">
          <Field label="标题" htmlFor="esc-title" required className="span-2">
            <input id="esc-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label="严重级别" htmlFor="esc-severity">
            <select id="esc-severity" className="select" value={severity} onChange={(e) => setSeverity(e.target.value as Severity)}>
              {SEVERITIES.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </Field>
          <div />
          <Field label="摘要" htmlFor="esc-summary" className="span-2">
            <textarea id="esc-summary" className="textarea" style={{ minHeight: 64 }} value={summary} onChange={(e) => setSummary(e.target.value)} />
          </Field>
        </div>
      ) : (
        <Field label="未解决的事故" htmlFor="esc-incident" required hint={openIncidents.length === 0 && !incidents.isPending ? '当前没有未解决的事故' : undefined}>
          <select id="esc-incident" className="select" value={incidentId} onChange={(e) => setIncidentId(e.target.value)}>
            <option value="">选择事故…</option>
            {openIncidents.map((item) => (
              <option key={item.id} value={item.id}>
                #{item.id} {item.title}
              </option>
            ))}
          </select>
        </Field>
      )}
      <div className="field">
        <span className="field-label">受影响的组件</span>
        {components.isPending ? (
          <span className="field-hint">加载组件…</span>
        ) : (components.data ?? []).length === 0 ? (
          <span className="field-hint">还没有状态页组件，可稍后在事故详情中关联。</span>
        ) : (
          <div className="check-grid">
            {(components.data ?? []).map((component) => (
              <label key={component.id} className="checkbox">
                <input type="checkbox" checked={componentIds.includes(component.id)} onChange={() => toggleComponent(component.id)} />
                {component.name}
              </label>
            ))}
          </div>
        )}
      </div>
      {componentIds.length > 0 && (
        <Field label="组件状态" htmlFor="esc-cstatus" hint="事故发布后，所选组件会在公开状态页显示该状态">
          <select id="esc-cstatus" className="select" value={componentStatus} onChange={(e) => setComponentStatus(e.target.value as PublicComponentStatus)}>
            {SETTABLE_COMPONENT_STATUSES.map((item) => (
              <option key={item} value={item}>
                {COMPONENT_STATUS[item].label}
              </option>
            ))}
          </select>
        </Field>
      )}
    </Dialog>
  )
}
