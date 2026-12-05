import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Plus, Trash2 } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router'
import { api, ApiError, errorMessage } from '../../api/client'
import { fetchers, keys } from '../../api/queries'
import type { Assertion, Probe, ProbeType } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Breadcrumb, Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { CopyOnceField } from '../../components/Secrets'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { useToast } from '../../components/Toast'
import { PROBE_TYPE_LABEL } from '../../lib/status'
import { ASSERTION_OPERATORS, ASSERTION_SOURCES, FORBIDDEN_OPTION_KEYS, formToOptions, OPTION_FIELDS, optionsToForm, TYPE_HINT, type OptField } from './probeOptions'
import { PushUsage } from './PushUsage'

interface CommonForm {
  name: string
  type: ProbeType
  interval: string
  timeout: string
  max_retries: string
  retry_interval: string
  retry_only_on_status_code_failure: boolean
  resend_interval: string
  upside_down: boolean
  external: boolean
  confirmation_k: string
  confirmation_t: string
  recovery_m: string
  recovery_t: string
  flap_window_seconds: string
  flap_threshold: string
  dedupe_window_seconds: string
  tag_ids: number[]
  parent: string
}

const EMPTY: CommonForm = {
  name: '',
  type: 'http',
  interval: '60',
  timeout: '',
  max_retries: '0',
  retry_interval: '60',
  retry_only_on_status_code_failure: false,
  resend_interval: '0',
  upside_down: false,
  external: false,
  confirmation_k: '1',
  confirmation_t: '0',
  recovery_m: '1',
  recovery_t: '0',
  flap_window_seconds: '600',
  flap_threshold: '6',
  dedupe_window_seconds: '300',
  tag_ids: [],
  parent: '',
}

const NUMERIC_FIELDS = [
  'interval',
  'max_retries',
  'retry_interval',
  'resend_interval',
  'confirmation_k',
  'confirmation_t',
  'recovery_m',
  'recovery_t',
  'flap_window_seconds',
  'flap_threshold',
  'dedupe_window_seconds',
] as const

const DEFAULT_PORTS: Partial<Record<ProbeType, string>> = { postgres: '5432', mysql: '3306', redis: '6379' }

const TYPE_ORDER: ProbeType[] = ['http', 'keyword', 'json_query', 'port', 'ping', 'dns', 'tls', 'postgres', 'mysql', 'redis', 'python', 'push', 'manual', 'group']

/** Option fields only relevant to a particular auth method. */
const AUTH_FIELDS: Record<string, string> = { auth_username: 'basic', token_url: 'oauth2-cc', client_id: 'oauth2-cc', scope: 'oauth2-cc' }

function probeToForm(probe: Probe): CommonForm {
  const str = (value: number | null | undefined, fallback = '') => (value === null || value === undefined ? fallback : String(value))
  return {
    name: probe.name,
    type: probe.type,
    interval: str(probe.interval, '60'),
    timeout: str(probe.timeout),
    max_retries: str(probe.max_retries, '0'),
    retry_interval: str(probe.retry_interval, '60'),
    retry_only_on_status_code_failure: Boolean(probe.retry_only_on_status_code_failure),
    resend_interval: str(probe.resend_interval, '0'),
    upside_down: Boolean(probe.upside_down),
    external: Boolean(probe.external),
    confirmation_k: str(probe.confirmation_k, '1'),
    confirmation_t: str(probe.confirmation_t, '0'),
    recovery_m: str(probe.recovery_m, '1'),
    recovery_t: str(probe.recovery_t, '0'),
    flap_window_seconds: str(probe.flap_window_seconds, '600'),
    flap_threshold: str(probe.flap_threshold, '6'),
    dedupe_window_seconds: str(probe.dedupe_window_seconds, '300'),
    tag_ids: probe.tags.map((tag) => tag.id),
    parent: str(probe.parent),
  }
}

export function ProbeFormPage() {
  const { id } = useParams()
  const probeId = id ? Number(id) : null
  const { can } = useAuth()
  const probe = useQuery({
    queryKey: keys.probe(probeId ?? 0),
    queryFn: ({ signal }) => fetchers.probe(probeId!, { signal }),
    enabled: probeId !== null,
  })

  const title = probeId ? '编辑探测' : '创建探测'
  const crumbs = (
    <Breadcrumb
      items={[{ label: '探测', to: '/app/probes' }, ...(probeId && probe.data ? [{ label: probe.data.name, to: `/app/probes/${probeId}` }] : []), { label: probeId ? '编辑' : '新建' }]}
    />
  )

  if (!can('probe:write')) {
    return (
      <>
        <Topbar title={crumbs} />
        <div className="content">
          <div className="card">
            <EmptyState title="没有编辑探测的权限" description="请联系管理员为你分配编辑者角色。" />
          </div>
        </div>
      </>
    )
  }

  return (
    <>
      <Topbar title={crumbs} />
      <div className="content probe-form-content">
        <div className="page-header">
          <div>
            <h1 className="page-title">{title}</h1>
            <p className="page-desc">探测按间隔执行；连续失败达到确认阈值后才会转为故障并打开 episode。</p>
          </div>
        </div>
        {probeId === null ? (
          <ProbeForm original={null} />
        ) : probe.isPending ? (
          <LoadingBlock />
        ) : probe.isError ? (
          <ErrorState error={probe.error} onRetry={() => probe.refetch()} />
        ) : (
          <ProbeForm original={probe.data} />
        )}
      </div>
    </>
  )
}

function ProbeForm({ original }: { original: Probe | null }) {
  const navigate = useNavigate()
  const toast = useToast()
  const queryClient = useQueryClient()
  const [form, setForm] = useState<CommonForm>(() => (original ? probeToForm(original) : EMPTY))
  const [options, setOptions] = useState<Record<string, string | boolean>>(() => (original ? optionsToForm(original.type, original.options ?? {}) : { method: 'GET' }))
  const [assertions, setAssertions] = useState<Assertion[]>(() => (original?.assertions ?? []).map((a) => ({ ...a, expected: a.expected === undefined || a.expected === null ? '' : String(a.expected) })))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [created, setCreated] = useState<Probe | null>(null)

  const tags = useQuery({ queryKey: keys.tags, queryFn: ({ signal }) => fetchers.tags({ signal }), staleTime: 60_000 })
  const groups = useQuery({ queryKey: ['probes', 'all'], queryFn: ({ signal }) => fetchers.allProbes({ signal }), staleTime: 30_000 })
  const groupOptions = useMemo(() => (groups.data ?? []).filter((p) => p.type === 'group' && p.id !== original?.id && !p.archived_at), [groups.data, original?.id])

  const fields = OPTION_FIELDS[form.type] ?? []
  const supportsAssertions = ['http', 'keyword', 'json_query'].includes(form.type)
  const authMethod = String(options.auth_method ?? 'none')

  const set = <K extends keyof CommonForm>(key: K, value: CommonForm[K]) => setForm((prev) => ({ ...prev, [key]: value }))
  const setOpt = (key: string, value: string | boolean) => setOptions((prev) => ({ ...prev, [key]: value }))
  const changeType = (type: ProbeType) => {
    set('type', type)
    // Prefill the conventional port for database probes when none is set yet.
    const port = DEFAULT_PORTS[type]
    if (port) setOptions((prev) => (prev.port ? prev : { ...prev, port }))
  }

  const validate = (): Record<string, string> => {
    const out: Record<string, string> = {}
    if (!form.name.trim()) out.name = '请填写名称'
    const interval = Number(form.interval)
    if (!Number.isFinite(interval) || interval < 1) out.interval = '间隔至少为 1 秒'
    if (form.timeout && Number(form.timeout) > interval) out.timeout = '超时不能超过间隔'
    for (const field of fields) {
      if (field.required && !String(options[field.key] ?? '').trim()) out[`opt.${field.key}`] = `请填写${field.label}`
    }
    const headers = String(options.headers ?? '')
    const forbidden = FORBIDDEN_OPTION_KEYS.find((key) => new RegExp(`(^|\\n)\\s*${key}\\s*:`, 'i').test(headers))
    if (forbidden) out['opt.headers'] = `请求头里不要放凭据（${forbidden}），请改用密钥`
    assertions.forEach((a, index) => {
      if (!a.source.trim()) out[`assert.${index}`] = '请填写来源'
    })
    return out
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const local = validate()
    setErrors(local)
    setFormError(null)
    if (Object.keys(local).length) return

    const body: Record<string, unknown> = {
      name: form.name.trim(),
      type: form.type,
      timeout: form.timeout ? Number(form.timeout) : null,
      retry_only_on_status_code_failure: form.retry_only_on_status_code_failure,
      upside_down: form.upside_down,
      external: form.external,
      tag_ids: form.tag_ids,
      parent: form.parent ? Number(form.parent) : null,
      options: formToOptions(form.type, options, original?.type === form.type ? (original.options ?? {}) : {}),
      assertions: supportsAssertions ? assertions.map((a) => ({ ...a, source: a.source.trim() })) : (original?.assertions ?? []),
    }
    for (const key of NUMERIC_FIELDS) if (form[key] !== '') body[key] = Number(form[key])

    setSaving(true)
    try {
      const saved = await api<Probe>(original ? `/api/v1/probes/${original.id}` : '/api/v1/probes', { method: original ? 'PATCH' : 'POST', body })
      await queryClient.invalidateQueries({ queryKey: keys.probes })
      await queryClient.invalidateQueries({ queryKey: keys.statusBar })
      if (!original && saved.push_token) {
        setCreated(saved)
        return
      }
      toast.success(original ? '探测已保存' : '探测已创建')
      navigate(`/app/probes/${saved.id}`)
    } catch (error) {
      if (error instanceof ApiError && error.code === 'validation_error') {
        const fieldErrors = error.fieldErrors()
        setErrors(fieldErrors)
        const known = new Set(['name', 'interval', 'timeout', 'options', 'assertions', 'tag_ids', 'parent', ...NUMERIC_FIELDS])
        const rest = Object.entries(fieldErrors).filter(([key]) => !known.has(key))
        setFormError(rest.length ? rest.map(([key, msg]) => `${key}：${msg}`).join('；') : '请检查标红的字段')
      } else {
        setFormError(errorMessage(error))
      }
    } finally {
      setSaving(false)
    }
  }

  const numberInput = (key: (typeof NUMERIC_FIELDS)[number] | 'timeout', label: string, hint?: string, placeholder?: string) => (
    <Field label={label} htmlFor={`f-${key}`} hint={hint} error={errors[key]}>
      <input id={`f-${key}`} className="input tabular" type="number" min={0} placeholder={placeholder} value={form[key]} aria-invalid={!!errors[key]} onChange={(e) => set(key, e.target.value)} />
    </Field>
  )

  return (
    <form className="card probe-form" onSubmit={submit} noValidate>
      {formError && (
        <div className="form-section">
          <div className="form-error" role="alert">
            {formError}
          </div>
        </div>
      )}

      <section className="form-section">
        <h2 className="form-section-title">基本信息</h2>
        <p className="form-section-desc">名称会出现在列表、告警与事故中。</p>
        <div className="form-grid">
          <Field label="名称" htmlFor="f-name" required error={errors.name}>
            <input id="f-name" className="input" value={form.name} aria-invalid={!!errors.name} onChange={(e) => set('name', e.target.value)} autoFocus={!original} />
          </Field>
          <Field label="类型" htmlFor="f-type" required hint={original ? '已创建的探测不能更改类型' : undefined}>
            <select id="f-type" className="select" value={form.type} disabled={!!original} onChange={(e) => changeType(e.target.value as ProbeType)}>
              {TYPE_ORDER.map((type) => (
                <option key={type} value={type}>
                  {PROBE_TYPE_LABEL[type]}
                </option>
              ))}
            </select>
          </Field>
          <Field label="检查间隔（秒）" htmlFor="f-interval" required error={errors.interval}>
            <input id="f-interval" className="input tabular" type="number" min={1} value={form.interval} aria-invalid={!!errors.interval} onChange={(e) => set('interval', e.target.value)} />
          </Field>
          <Field label="超时（秒）" htmlFor="f-timeout" hint={`留空则为间隔的 80%（${Math.max(1, Math.round(Number(form.interval || 0) * 0.8))} 秒）`} error={errors.timeout}>
            <input id="f-timeout" className="input tabular" type="number" min={1} value={form.timeout} aria-invalid={!!errors.timeout} onChange={(e) => set('timeout', e.target.value)} />
          </Field>
          <Field label="标签" className="span-2" error={errors.tag_ids}>
            <div className="tag-picker">
              {tags.data?.length ? (
                tags.data.map((tag) => {
                  const on = form.tag_ids.includes(tag.id)
                  return (
                    <button
                      key={tag.id}
                      type="button"
                      className={`tag-option ${on ? 'is-on' : ''}`}
                      aria-pressed={on}
                      onClick={() => set('tag_ids', on ? form.tag_ids.filter((x) => x !== tag.id) : [...form.tag_ids, tag.id])}
                    >
                      <i style={{ background: tag.color || 'var(--text-muted)' }} />
                      {tag.name}
                    </button>
                  )
                })
              ) : (
                <span className="field-hint">暂无标签</span>
              )}
            </div>
          </Field>
          {form.type !== 'group' && (
            <Field label="父分组" htmlFor="f-parent" hint="只能选择「分组」类型的探测" error={errors.parent}>
              <select id="f-parent" className="select" value={form.parent} onChange={(e) => set('parent', e.target.value)}>
                <option value="">无</option>
                {groupOptions.map((group) => (
                  <option key={group.id} value={group.id}>
                    {group.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <div className="span-2 probe-external-toggle">
            <label className="checkbox">
              <input type="checkbox" checked={form.external} onChange={(e) => set('external', e.target.checked)} />
              外部依赖（第三方服务）
            </label>
            <p className="field-hint">
              用于 CDN、支付网关、上游 API 等不归我方负责的服务。它故障时探测本身照常显示故障，但不会把关联组件和状态页的总体状态拉成“中断”，也不拉低组件可用率；公开状态页会在“外部依赖”中单独显示为“非我方故障”，并且不会触发自动升级为事故。
            </p>
          </div>
        </div>
      </section>

      <section className="form-section">
        <h2 className="form-section-title">{PROBE_TYPE_LABEL[form.type]} 配置</h2>
        <p className="form-section-desc">{TYPE_HINT[form.type] ?? '凭据（密码、令牌等）不能写在配置里，请在创建后写入「密钥」。'}</p>
        {errors.options && <div className="form-error" style={{ marginBottom: 14 }}>{errors.options}</div>}
        {fields.length > 0 ? (
          <div className="form-grid">
            {fields
              .filter((field) => !AUTH_FIELDS[field.key] || AUTH_FIELDS[field.key] === authMethod)
              .map((field) => (
                <OptionInput key={field.key} field={field} value={options[field.key]} error={errors[`opt.${field.key}`]} onChange={(value) => setOpt(field.key, value)} />
              ))}
          </div>
        ) : (
          <div className="field-hint">此类型没有额外配置项。</div>
        )}
      </section>

      {supportsAssertions && (
        <section className="form-section">
          <h2 className="form-section-title">断言</h2>
          <p className="form-section-desc">fatal 断言失败会让本次检查判为失败；observe 只记录结果，不影响状态。</p>
          {errors.assertions && <div className="form-error" style={{ marginBottom: 14 }}>{errors.assertions}</div>}
          <AssertionsEditor value={assertions} onChange={setAssertions} errors={errors} />
        </section>
      )}

      <details className="form-section form-advanced" open={Boolean(original && hasAdvancedErrors(errors))}>
        <summary>
          <ChevronRight size={15} aria-hidden />
          <span>
            <span className="form-section-title">高级：重试、确认与抖动</span>
            <span className="form-section-desc" style={{ display: 'block', margin: 0 }}>
              默认值适合大多数场景；修改确认/恢复/抖动规则会提升规则版本号。
            </span>
          </span>
        </summary>
        <div className="form-grid form-grid-3" style={{ marginTop: 16 }}>
          {numberInput('max_retries', '失败重试次数', '标记为确认中前的立即重试')}
          {numberInput('retry_interval', '重试间隔（秒）')}
          {numberInput('resend_interval', '重复通知间隔（次）', '0 表示不重复')}
          {numberInput('confirmation_k', '确认次数 K', '连续失败 K 次转为故障')}
          {numberInput('confirmation_t', '确认时长 T（秒）', '且持续至少 T 秒，0 为不限')}
          {numberInput('dedupe_window_seconds', '去重窗口（秒）')}
          {numberInput('recovery_m', '恢复次数 M', '连续成功 M 次视为恢复')}
          {numberInput('recovery_t', '恢复时长 T（秒）')}
          <div />
          {numberInput('flap_window_seconds', '抖动窗口（秒）')}
          {numberInput('flap_threshold', '抖动阈值（次）', '窗口内状态切换达到此值标记为抖动')}
          <div />
          <label className="checkbox span-2">
            <input type="checkbox" checked={form.retry_only_on_status_code_failure} onChange={(e) => set('retry_only_on_status_code_failure', e.target.checked)} />
            仅在 HTTP 状态码失败时重试
          </label>
          <label className="checkbox">
            <input type="checkbox" checked={form.upside_down} onChange={(e) => set('upside_down', e.target.checked)} />
            反转结果（成功视为故障）
          </label>
        </div>
      </details>

      <div className="form-section">
        <div className="form-actions">
          <Button onClick={() => navigate(original ? `/app/probes/${original.id}` : '/app/probes')}>取消</Button>
          <Button type="submit" variant="primary" loading={saving}>
            {original ? '保存' : '创建探测'}
          </Button>
        </div>
      </div>

      <Dialog
        open={!!created}
        onClose={() => created && navigate(`/app/probes/${created.id}`)}
        title="Push 探测已创建"
        description="外部任务按下面的地址定期上报心跳；超过间隔未上报会判为失败。"
        size="lg"
        footer={
          <Button variant="primary" onClick={() => created && navigate(`/app/probes/${created.id}`)}>
            我已保存，前往详情
          </Button>
        }
      >
        {created?.push_token && (
          <>
            <CopyOnceField label="Push Token" value={created.push_token} />
            <PushUsage token={created.push_token} />
          </>
        )}
      </Dialog>
    </form>
  )
}

function hasAdvancedErrors(errors: Record<string, string>): boolean {
  return NUMERIC_FIELDS.some((key) => key !== 'interval' && errors[key])
}

function OptionInput({ field, value, error, onChange }: { field: OptField; value: string | boolean | undefined; error?: string; onChange: (value: string | boolean) => void }) {
  const id = `opt-${field.key}`
  if (field.kind === 'bool') {
    return (
      <label className={`checkbox ${field.wide ? 'span-2' : ''}`} style={{ alignSelf: 'end', minHeight: 34 }}>
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
        {field.label}
      </label>
    )
  }
  const text = typeof value === 'string' ? value : ''
  return (
    <Field label={field.label} htmlFor={id} required={field.required} hint={field.hint} error={error} className={field.wide || field.kind === 'textarea' || field.kind === 'headers' ? 'span-2' : undefined}>
      {field.kind === 'select' ? (
        <select id={id} className="select" value={text || field.choices?.[0]?.value} onChange={(e) => onChange(e.target.value)}>
          {field.choices?.map((choice) => (
            <option key={choice.value} value={choice.value}>
              {choice.label}
            </option>
          ))}
        </select>
      ) : field.kind === 'textarea' || field.kind === 'headers' ? (
        <textarea id={id} className="textarea mono" rows={field.kind === 'headers' ? 3 : 4} placeholder={field.placeholder} value={text} aria-invalid={!!error} onChange={(e) => onChange(e.target.value)} spellCheck={false} />
      ) : (
        <input id={id} className={`input ${field.kind === 'number' ? 'tabular' : ''}`} type={field.kind === 'number' ? 'number' : 'text'} placeholder={field.placeholder} value={text} aria-invalid={!!error} onChange={(e) => onChange(e.target.value)} spellCheck={false} />
      )}
    </Field>
  )
}

function AssertionsEditor({ value, onChange, errors }: { value: Assertion[]; onChange: (value: Assertion[]) => void; errors: Record<string, string> }) {
  const update = (index: number, patch: Partial<Assertion>) => onChange(value.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  return (
    <div className="stack stack-sm">
      {value.length > 0 && (
        <div className="assert-grid assert-head" aria-hidden>
          <span>来源</span>
          <span>运算符</span>
          <span>期望值</span>
          <span>级别</span>
          <span />
        </div>
      )}
      <datalist id="assert-sources">
        {ASSERTION_SOURCES.map((source) => (
          <option key={source} value={source} />
        ))}
      </datalist>
      {value.map((item, index) => (
        <div key={index} className="assert-grid">
          <input className="input mono" list="assert-sources" aria-label="来源" placeholder="status_code" value={item.source} aria-invalid={!!errors[`assert.${index}`]} onChange={(e) => update(index, { source: e.target.value })} />
          <select className="select" aria-label="运算符" value={item.operator} onChange={(e) => update(index, { operator: e.target.value })}>
            {ASSERTION_OPERATORS.map((op) => (
              <option key={op} value={op}>
                {op}
              </option>
            ))}
          </select>
          <input className="input mono" aria-label="期望值" value={item.expected} disabled={item.operator === 'exists' || item.operator === 'is_json'} onChange={(e) => update(index, { expected: e.target.value })} />
          <select className="select" aria-label="级别" value={item.severity} onChange={(e) => update(index, { severity: e.target.value as Assertion['severity'] })}>
            <option value="fatal">fatal</option>
            <option value="observe">observe</option>
          </select>
          <Button variant="ghost" iconOnly icon={<Trash2 />} aria-label="删除断言" onClick={() => onChange(value.filter((_, i) => i !== index))} />
        </div>
      ))}
      <div>
        <Button size="sm" icon={<Plus />} onClick={() => onChange([...value, { source: 'status_code', operator: 'equals', expected: '200', severity: 'fatal' }])}>
          添加断言
        </Button>
      </div>
    </div>
  )
}
