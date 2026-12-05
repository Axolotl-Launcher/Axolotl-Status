import { useState, type FormEvent } from 'react'
import { api, ApiError, errorMessage, refreshCsrf } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { Button } from '../../components/Button'
import { Field } from '../../components/Field'
import { useToast } from '../../components/Toast'
import { ROLE_LABEL } from '../../lib/status'
import { SectionCard } from './shared'

export function AccountSection() {
  const { user } = useAuth()
  if (!user) return null
  return (
    <div className="stack">
      <SectionCard title="账号信息">
        <div className="card-body">
          <dl className="dl">
            <dt>用户名</dt>
            <dd>{user.username}</dd>
            <dt>邮箱</dt>
            <dd>{user.email || <span className="faint">未设置</span>}</dd>
            <dt>角色</dt>
            <dd>{ROLE_LABEL[user.role] ?? user.role}</dd>
            <dt>权限</dt>
            <dd>
              <div className="row row-wrap" style={{ gap: 6 }}>
                {user.permissions.map((perm) => (
                  <span key={perm} className="tag-chip mono">
                    {perm}
                  </span>
                ))}
              </div>
            </dd>
          </dl>
        </div>
      </SectionCard>
      <PasswordCard />
    </div>
  )
}

function PasswordCard() {
  const toast = useToast()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setFormError(null)
    if (next !== confirm) {
      setErrors({ confirm: '两次输入的新密码不一致' })
      return
    }
    setErrors({})
    setBusy(true)
    try {
      await api('/api/v1/auth/password', { method: 'POST', body: { current_password: current, new_password: next } })
      // The session hash is updated server-side; refresh the CSRF token to be safe.
      await refreshCsrf()
      setCurrent('')
      setNext('')
      setConfirm('')
      toast.success('密码已更新')
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error') {
        const fields = err.fieldErrors()
        setErrors(fields)
        if (!fields.current_password && !fields.new_password) setFormError(errorMessage(err))
      } else {
        setFormError(errorMessage(err))
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <SectionCard title="修改密码" description="修改后当前会话保持登录，其他设备上的会话需要重新登录。">
      <form className="card-body stack" onSubmit={submit} style={{ maxWidth: 440 }}>
        {formError && <div className="form-error">{formError}</div>}
        <Field label="当前密码" htmlFor="pw-current" required error={errors.current_password}>
          <input id="pw-current" className="input" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} aria-invalid={!!errors.current_password} />
        </Field>
        <Field label="新密码" htmlFor="pw-new" required error={errors.new_password} hint="至少 8 位，不能过于简单或与用户名相似。">
          <input id="pw-new" className="input" type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} aria-invalid={!!errors.new_password} />
        </Field>
        <Field label="确认新密码" htmlFor="pw-confirm" required error={errors.confirm}>
          <input id="pw-confirm" className="input" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-invalid={!!errors.confirm} />
        </Field>
        <div>
          <Button type="submit" variant="primary" loading={busy}>
            更新密码
          </Button>
        </div>
      </form>
    </SectionCard>
  )
}
