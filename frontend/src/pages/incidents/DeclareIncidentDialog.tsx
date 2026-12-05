import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { keys } from '../../api/queries'
import type { Incident, Severity, Stage } from '../../api/types'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { fromLocalInput, toLocalInput } from '../../lib/format'
import { SEVERITIES, SEVERITY, STAGE, STAGES } from '../../lib/status'

interface FormState {
  title: string
  severity: Severity
  stage: Stage
  summary: string
  impact: string
  started_at: string
}

const blank = (): FormState => ({
  title: '',
  severity: 'Medium',
  stage: 'investigating',
  summary: '',
  impact: '',
  started_at: toLocalInput(new Date().toISOString()),
})

/** "Declare incident" dialog shared by the overview and the incident list. Navigates to the new incident. */
export function DeclareIncidentDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate()
  const [form, setForm] = useState<FormState>(blank)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (open) {
      setForm(blank())
      setFieldErrors({})
      setError(null)
    }
  }, [open])

  const create = useAction(
    (body: Record<string, unknown>) => api<Incident>('/api/v1/incidents', { method: 'POST', body }),
    {
      invalidate: [keys.incidents, keys.statusBar],
      success: '事故已声明',
      toastError: false,
      onSuccess: (incident) => {
        onClose()
        navigate(`/app/incidents/${incident.id}`)
      },
    },
  )

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((prev) => ({ ...prev, [key]: value }))

  const submit = async () => {
    setError(null)
    setFieldErrors({})
    try {
      await create.mutateAsync({
        title: form.title.trim(),
        severity: form.severity,
        stage: form.stage,
        summary: form.summary,
        impact: form.impact,
        started_at: fromLocalInput(form.started_at) ?? undefined,
      })
    } catch (err) {
      if (err instanceof ApiError) setFieldErrors(err.fieldErrors())
      setError(errorMessage(err))
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="声明事故"
      description="事故创建后默认是草稿，发布后才会出现在公开状态页。"
      size="lg"
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={create.isPending} disabled={!form.title.trim()}>
            声明事故
          </Button>
        </>
      }
    >
      {error && <div className="form-error">{error}</div>}
      <div className="form-grid">
        <Field label="标题" htmlFor="inc-title" required error={fieldErrors.title} className="span-2">
          <input id="inc-title" className="input" autoFocus value={form.title} onChange={(e) => set('title', e.target.value)} placeholder="例如：订单服务部分不可用" />
        </Field>
        <Field label="严重级别" htmlFor="inc-severity" error={fieldErrors.severity}>
          <select id="inc-severity" className="select" value={form.severity} onChange={(e) => set('severity', e.target.value as Severity)}>
            {SEVERITIES.map((item) => (
              <option key={item} value={item}>
                {SEVERITY[item].label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="阶段" htmlFor="inc-stage" error={fieldErrors.stage}>
          <select id="inc-stage" className="select" value={form.stage} onChange={(e) => set('stage', e.target.value as Stage)}>
            {STAGES.filter((s) => s !== 'resolved').map((item) => (
              <option key={item} value={item}>
                {STAGE[item].label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="开始时间" htmlFor="inc-started" hint="按浏览器本地时区填写" error={fieldErrors.started_at}>
          <input id="inc-started" type="datetime-local" className="input" value={form.started_at} onChange={(e) => set('started_at', e.target.value)} />
        </Field>
        <div />
        <Field label="摘要" htmlFor="inc-summary" error={fieldErrors.summary} className="span-2">
          <textarea id="inc-summary" className="textarea" value={form.summary} onChange={(e) => set('summary', e.target.value)} placeholder="发生了什么，当前已知的情况" />
        </Field>
        <Field label="影响" htmlFor="inc-impact" error={fieldErrors.impact} className="span-2">
          <textarea id="inc-impact" className="textarea" style={{ minHeight: 64 }} value={form.impact} onChange={(e) => set('impact', e.target.value)} placeholder="受影响的用户与功能" />
        </Field>
      </div>
    </Dialog>
  )
}
