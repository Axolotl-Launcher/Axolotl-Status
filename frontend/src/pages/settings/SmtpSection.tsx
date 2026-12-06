import { useQuery } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { SmtpConfig, SmtpSecurity } from '../../api/types'
import { Button } from '../../components/Button'
import { Field } from '../../components/Field'
import { SecretInput } from '../../components/Secrets'
import { ErrorState, LoadingBlock } from '../../components/States'
import { useToast } from '../../components/Toast'
import { formatDateTime } from '../../lib/format'
import { SectionCard } from './shared'

const smtpKey = keys.admin('smtp')

const DEFAULT_PORT: Record<SmtpSecurity, string> = {
  starttls: '587',
  ssl: '465',
  none: '25',
}

interface SmtpFormState {
  enabled: boolean
  host: string
  port: string
  username: string
  password: string
  clearPassword: boolean
  security: SmtpSecurity
  fromEmail: string
  timeout: string
}

function toFormState(cfg: SmtpConfig): SmtpFormState {
  return {
    enabled: cfg.enabled,
    host: cfg.host,
    port: String(cfg.port),
    username: cfg.username,
    password: '',
    clearPassword: false,
    security: cfg.security,
    fromEmail: cfg.from_email,
    timeout: String(cfg.timeout),
  }
}

export function SmtpSection() {
  return (
    <div className="stack">
      <SmtpForm />
      <SmtpTestCard />
    </div>
  )
}

function SmtpForm() {
  const toast = useToast()
  const smtp = useQuery({ queryKey: smtpKey, queryFn: ({ signal }) => fetchers.smtp({ signal }) })
  const [form, setForm] = useState<SmtpFormState | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  const save = useAction((body: Record<string, unknown>) => api<SmtpConfig>('/api/v1/admin/smtp', { method: 'PATCH', body }), {
    invalidate: [smtpKey],
    toastError: false,
  })

  useEffect(() => {
    if (smtp.data && !form) setForm(toFormState(smtp.data))
  }, [smtp.data, form])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!form) return
    setErrors({})
    setFormError(null)
    const body: Record<string, unknown> = {
      enabled: form.enabled,
      host: form.host.trim(),
      port: Number(form.port),
      username: form.username.trim(),
      security: form.security,
      from_email: form.fromEmail.trim(),
      timeout: Number(form.timeout),
    }
    if (form.clearPassword) body.clear_password = true
    else if (form.password) body.password = form.password

    try {
      const saved = await save.mutateAsync(body)
      setForm(toFormState(saved))
      toast.success('SMTP 配置已保存')
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error' && Object.keys(err.fieldErrors()).length) setErrors(err.fieldErrors())
      else setFormError(errorMessage(err))
    }
  }

  const onSecurityChange = (next: SmtpSecurity) => {
    setForm((prev) => {
      if (!prev) return prev
      const isDefaultPort = Object.values(DEFAULT_PORT).includes(prev.port)
      return { ...prev, security: next, port: isDefaultPort ? DEFAULT_PORT[next] : prev.port }
    })
  }

  const desc = smtp.data
    ? `用于发送通知渠道邮件与状态页订阅确认邮件。未启用时回退到环境变量（当前 ${smtp.data.env_host || 'localhost'}）。最后修改于 ${formatDateTime(smtp.data.updated_at)}。`
    : '用于发送通知渠道邮件与状态页订阅确认邮件。'

  return (
    <SectionCard title="SMTP 发信配置" description={desc}>
      {smtp.isPending || !form ? (
        smtp.isError ? <ErrorState error={smtp.error} onRetry={() => smtp.refetch()} /> : <LoadingBlock />
      ) : (
        <form className="card-body stack" onSubmit={submit}>
          {formError && <div className="form-error" role="alert">{formError}</div>}
          <label className="checkbox">
            <input type="checkbox" checked={form.enabled} onChange={(e) => setForm((prev) => (prev ? { ...prev, enabled: e.target.checked } : prev))} />
            启用自定义 SMTP 发信
          </label>
          <div className="form-grid">
            <Field label="SMTP 服务器" htmlFor="smtp-host" required={form.enabled} error={errors.host} hint="例如 smtp.example.com 或 smtp.qq.com。">
              <input
                id="smtp-host"
                className="input mono"
                required={form.enabled}
                placeholder="smtp.example.com"
                value={form.host}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, host: e.target.value } : prev))}
                aria-invalid={!!errors.host}
              />
            </Field>
            <Field label="端口" htmlFor="smtp-port" required error={errors.port} hint="常用：STARTTLS 587、SSL/TLS 465、无加密 25。">
              <input
                id="smtp-port"
                className="input tabular"
                type="number"
                min={1}
                max={65535}
                required
                value={form.port}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, port: e.target.value } : prev))}
                aria-invalid={!!errors.port}
              />
            </Field>
            <Field label="加密方式" htmlFor="smtp-security" error={errors.security}>
              <select id="smtp-security" className="select" value={form.security} onChange={(e) => onSecurityChange(e.target.value as SmtpSecurity)}>
                <option value="starttls">STARTTLS（推荐，587）</option>
                <option value="ssl">SSL/TLS（465）</option>
                <option value="none">无加密（25）</option>
              </select>
            </Field>
            <Field label="超时时间（秒）" htmlFor="smtp-timeout" required error={errors.timeout}>
              <input
                id="smtp-timeout"
                className="input tabular"
                type="number"
                min={1}
                max={60}
                required
                value={form.timeout}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, timeout: e.target.value } : prev))}
                aria-invalid={!!errors.timeout}
              />
            </Field>
            <Field
              label="发件人地址"
              htmlFor="smtp-from"
              error={errors.from_email}
              hint={`留空则使用默认发件人（${smtp.data?.default_from_email ?? 'status@localhost'}）。支持「名称 <mail@example.com>」格式。`}
              className="span-2"
            >
              <input
                id="smtp-from"
                className="input mono"
                placeholder={smtp.data?.default_from_email ?? 'status@example.com'}
                value={form.fromEmail}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, fromEmail: e.target.value } : prev))}
                aria-invalid={!!errors.from_email}
              />
            </Field>
            <Field label="用户名" htmlFor="smtp-user" error={errors.username} hint="无需认证时留空。">
              <input
                id="smtp-user"
                className="input mono"
                autoComplete="off"
                placeholder="status@example.com"
                value={form.username}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, username: e.target.value } : prev))}
                aria-invalid={!!errors.username}
              />
            </Field>
            <Field
              label="密码 / 授权码"
              htmlFor="smtp-pass"
              error={errors.password}
              hint={smtp.data?.has_password ? '已加密保存。留空表示不修改。' : '将使用 Fernet 加密保存，保存后不可再查看。'}
            >
              <SecretInput
                id="smtp-pass"
                value={form.password}
                disabled={form.clearPassword}
                placeholder={smtp.data?.has_password ? '••••••••' : ''}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, password: e.target.value } : prev))}
                aria-invalid={!!errors.password}
              />
            </Field>
          </div>
          {smtp.data?.has_password && (
            <label className="checkbox">
              <input
                type="checkbox"
                checked={form.clearPassword}
                onChange={(e) => setForm((prev) => (prev ? { ...prev, clearPassword: e.target.checked, password: e.target.checked ? '' : prev.password } : prev))}
              />
              清除已保存的 SMTP 密码
            </label>
          )}
          <div>
            <Button type="submit" variant="primary" loading={save.isPending}>
              保存配置
            </Button>
          </div>
        </form>
      )}
    </SectionCard>
  )
}

function SmtpTestCard() {
  const toast = useToast()
  const [to, setTo] = useState('')
  const [error, setError] = useState<string | null>(null)

  const sendTest = useAction(
    (recipient: string) => api<{ ok: boolean; to: string[] }>('/api/v1/admin/smtp/test', { method: 'POST', body: { to: recipient } }),
    { toastError: false },
  )

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    try {
      const res = await sendTest.mutateAsync(to.trim())
      toast.success(`测试邮件已发送至 ${res.to.join(', ')}`)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error') {
        const fields = err.fieldErrors()
        setError(fields.to || errorMessage(err))
      } else {
        setError(errorMessage(err))
      }
    }
  }

  return (
    <SectionCard title="发送测试邮件" description="使用当前已保存的发信配置发送测试邮件，验证服务器连通性与认证信息。">
      <form className="card-body stack" onSubmit={submit}>
        {error && <div className="form-error" role="alert">{error}</div>}
        <Field label="收件邮箱" htmlFor="smtp-test-to" required hint="支持多个邮箱，用英文逗号、分号或空格分隔。">
          <div className="row">
            <input
              id="smtp-test-to"
              className="input mono"
              required
              placeholder="ops@example.com, oncall@example.com"
              value={to}
              onChange={(e) => setTo(e.target.value)}
            />
            <Button type="submit" icon={<Send />} loading={sendTest.isPending} disabled={!to.trim()}>
              发送测试
            </Button>
          </div>
        </Field>
      </form>
    </SectionCard>
  )
}
