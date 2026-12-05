import { useQuery } from '@tanstack/react-query'
import { Pencil, Plus, Trash2, Zap } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { AutoEscalationRule, Severity } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog, Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { ActionMenu } from '../../components/Menu'
import { Pill, SeverityBadge } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { errorClassLabel, SEVERITIES } from '../../lib/status'
import { Clip, SectionCard } from './shared'

const rulesKey = keys.admin('escalation-rules')
const CONDITION_EXAMPLE = '{\n  "error_class": ["timeout", "http_status"],\n  "flapping": false\n}'

/** Human summary of the condition keys the engine understands (engine/escalation.py). */
function describeCondition(condition: unknown): string {
  if (!condition || typeof condition !== 'object' || Object.keys(condition).length === 0) return '任意新开 Episode'
  const c = condition as Record<string, unknown>
  const parts: string[] = []
  if (c.error_class) {
    const list = Array.isArray(c.error_class) ? c.error_class : [c.error_class]
    parts.push(`错误类：${list.map((item) => errorClassLabel(String(item))).join(' / ')}`)
  }
  if ('flapping' in c) parts.push(c.flapping ? '仅抖动' : '排除抖动')
  const unknown = Object.keys(c).filter((key) => key !== 'error_class' && key !== 'flapping')
  if (unknown.length) parts.push(`未识别字段：${unknown.join(', ')}`)
  return parts.join('；')
}

export function EscalationSection() {
  const rules = useQuery({ queryKey: rulesKey, queryFn: ({ signal }) => fetchers.escalationRules({ signal }) })
  const probes = useQuery({ queryKey: [...keys.probes, 'all'], queryFn: ({ signal }) => fetchers.allProbes({ signal }) })
  const [editing, setEditing] = useState<AutoEscalationRule | 'new' | null>(null)
  const [deleting, setDeleting] = useState<AutoEscalationRule | null>(null)
  const toggle = useAction(({ id, enabled }: { id: number; enabled: boolean }) => api(`/api/v1/auto-escalation-rules/${id}`, { method: 'PATCH', body: { enabled } }), {
    invalidate: [rulesKey],
    success: '规则已更新',
  })
  const remove = useAction((id: number) => api(`/api/v1/auto-escalation-rules/${id}`, { method: 'DELETE' }), { invalidate: [rulesKey], success: '规则已删除', toastError: false })
  const probeName = (id: number | null | undefined) => (id ? (probes.data?.find((p) => p.id === id)?.name ?? `探测 #${id}`) : null)

  return (
    <>
      <SectionCard
        flush
        title="自动升级规则"
        description="新开 Episode 命中已启用的规则时自动创建事故；多条命中时取严重级别最高的一条。"
        actions={
          <Button variant="primary" icon={<Plus />} onClick={() => setEditing('new')}>
            添加规则
          </Button>
        }
      >
        {rules.isPending ? (
          <LoadingBlock />
        ) : rules.isError ? (
          <ErrorState error={rules.error} onRetry={() => rules.refetch()} />
        ) : rules.data.length === 0 ? (
          <EmptyState icon={<Zap />} title="还没有自动升级规则" description="未配置规则时，Episode 只能在收件箱里手动升级为事故。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>适用探测</th>
                  <th>条件</th>
                  <th>严重级别</th>
                  <th>状态</th>
                  <th className="num">操作</th>
                </tr>
              </thead>
              <tbody>
                {rules.data.map((rule) => (
                  <tr key={rule.id}>
                    <td className="cell-main">
                      <Clip text={rule.name} max={200} />
                    </td>
                    <td>{probeName(rule.probe) ?? <span className="muted">全部探测</span>}</td>
                    <td>
                      <Clip text={describeCondition(rule.condition)} max={280} />
                    </td>
                    <td>
                      <SeverityBadge severity={rule.severity} />
                    </td>
                    <td>{rule.enabled ? <Pill tone="success" dot>启用</Pill> : <Pill tone="neutral">已停用</Pill>}</td>
                    <td className="num">
                      <div className="row" style={{ justifyContent: 'flex-end' }}>
                        <Button size="sm" loading={toggle.isPending && toggle.variables?.id === rule.id} onClick={() => toggle.mutate({ id: rule.id, enabled: !rule.enabled })}>
                          {rule.enabled ? '停用' : '启用'}
                        </Button>
                        <ActionMenu
                          actions={[
                            { label: '编辑', icon: <Pencil />, onSelect: () => setEditing(rule) },
                            'sep',
                            { label: '删除', icon: <Trash2 />, danger: true, onSelect: () => setDeleting(rule) },
                          ]}
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
      <RuleDialog key={editing === 'new' ? 'new' : (editing?.id ?? 'none')} rule={editing} probes={probes.data ?? []} onClose={() => setEditing(null)} />
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => remove.mutateAsync(deleting!.id)}
        title={`删除规则「${deleting?.name ?? ''}」？`}
        description="已创建的事故不受影响。"
        confirmLabel="删除"
        danger
      />
    </>
  )
}

function RuleDialog({ rule, probes, onClose }: { rule: AutoEscalationRule | 'new' | null; probes: Array<{ id: number; name: string }>; onClose: () => void }) {
  const existing = rule && rule !== 'new' ? rule : null
  const [name, setName] = useState(existing?.name ?? '')
  const [probe, setProbe] = useState(existing?.probe ? String(existing.probe) : '')
  const [severity, setSeverity] = useState<Severity>(existing?.severity ?? 'Medium')
  const [enabled, setEnabled] = useState(existing?.enabled ?? false)
  const [condition, setCondition] = useState(() => {
    const value = existing?.condition
    return value && typeof value === 'object' && Object.keys(value).length ? JSON.stringify(value, null, 2) : ''
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  const save = useAction(
    (body: Record<string, unknown>) =>
      existing ? api(`/api/v1/auto-escalation-rules/${existing.id}`, { method: 'PATCH', body }) : api('/api/v1/auto-escalation-rules', { method: 'POST', body }),
    { invalidate: [rulesKey], success: existing ? '规则已更新' : '规则已创建', toastError: false },
  )

  const submit = async () => {
    setErrors({})
    setFormError(null)
    let parsed: unknown = {}
    if (condition.trim()) {
      try {
        parsed = JSON.parse(condition)
      } catch {
        setErrors({ condition: 'JSON 格式不正确' })
        return
      }
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        setErrors({ condition: '条件必须是 JSON 对象' })
        return
      }
    }
    try {
      await save.mutateAsync({ name: name.trim(), probe: probe ? Number(probe) : null, severity, enabled, condition: parsed })
      onClose()
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error' && Object.keys(err.fieldErrors()).length) setErrors(err.fieldErrors())
      else setFormError(errorMessage(err))
    }
  }

  return (
    <Dialog
      open={rule !== null}
      onClose={onClose}
      title={existing ? '编辑自动升级规则' : '添加自动升级规则'}
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            保存
          </Button>
        </>
      }
    >
      {formError && <div className="form-error">{formError}</div>}
      <Field label="名称" htmlFor="rule-name" required error={errors.name}>
        <input id="rule-name" className="input" required autoFocus maxLength={128} value={name} onChange={(e) => setName(e.target.value)} aria-invalid={!!errors.name} />
      </Field>
      <div className="form-grid">
        <Field label="适用探测" htmlFor="rule-probe" error={errors.probe}>
          <select id="rule-probe" className="select" value={probe} onChange={(e) => setProbe(e.target.value)}>
            <option value="">全部探测</option>
            {probes.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="事故严重级别" htmlFor="rule-severity" error={errors.severity}>
          <select id="rule-severity" className="select" value={severity} onChange={(e) => setSeverity(e.target.value as Severity)}>
            {SEVERITIES.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field
        label="匹配条件（JSON）"
        htmlFor="rule-condition"
        error={errors.condition}
        hint={
          <>
            留空匹配所有新开 Episode。支持 <code className="mono">error_class</code>（字符串或数组，如 timeout、http_status、dns、tls、tcp、assertion）和 <code className="mono">flapping</code>（true / false）。
          </>
        }
      >
        <textarea id="rule-condition" className="textarea mono" rows={6} placeholder={CONDITION_EXAMPLE} value={condition} onChange={(e) => setCondition(e.target.value)} aria-invalid={!!errors.condition} spellCheck={false} />
      </Field>
      <label className="checkbox">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        启用此规则
      </label>
    </Dialog>
  )
}
