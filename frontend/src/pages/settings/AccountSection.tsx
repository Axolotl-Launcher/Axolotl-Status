import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link2, Unlink } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { api, ApiError, errorMessage, refreshCsrf } from '../../api/client'
import type { User } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { Pill } from '../../components/StatusPill'
import { useToast } from '../../components/Toast'
import { ROLE_LABEL } from '../../lib/status'
import { SectionCard } from './shared'

interface AuthProviders {
  github: {
    enabled: boolean
    orgs: string[]
  }
}

const GITHUB_LINK_ERROR: Record<string, string> = {
  access_denied: '已取消 GitHub 授权。',
  invalid_state: '绑定状态已过期或校验失败，请重试。',
  org_required: '你的 GitHub 账号不属于允许接入的 Organization 成员。',
  already_linked: '该 GitHub 账号已绑定到其他用户，无法重复绑定。',
  not_configured: '服务端尚未配置 GitHub OAuth。',
  exchange_failed: 'GitHub 授权凭证交换失败，请稍后重试。',
  github_error: '无法连接 GitHub 验证身份，请稍后重试。',
}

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
      <GitHubLinkCard user={user} />
      {user.has_usable_password !== false && <PasswordCard />}
    </div>
  )
}

function GitHubLinkCard({ user }: { user: User }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [linkError, setLinkError] = useState<string | null>(null)
  const [unlinking, setUnlinking] = useState(false)

  const providers = useQuery({
    queryKey: ['auth', 'providers'],
    queryFn: ({ signal }) => api<AuthProviders>('/api/v1/auth/providers', { anonymous: true, signal }),
    staleTime: 60_000,
    retry: false,
  })

  useEffect(() => {
    const linked = params.get('github_linked')
    const err = params.get('github_error')
    if (!linked && !err) return
    if (linked) {
      toast.success('已成功绑定 GitHub 账号')
      void queryClient.invalidateQueries({ queryKey: ['auth', 'me'] })
    } else if (err) {
      setLinkError(GITHUB_LINK_ERROR[err] ?? 'GitHub 账号绑定失败，请重试。')
    }
    const next = new URLSearchParams(params)
    next.delete('github_linked')
    next.delete('github_error')
    setParams(next, { replace: true })
  }, [params, setParams, toast, queryClient])

  const github = providers.data?.github
  const linkedLogin = user.github_login || ''
  if (!github?.enabled && !linkedLogin) return null

  const canUnlink = user.has_usable_password !== false

  const confirmUnlink = async () => {
    const updated = await api<User>('/api/v1/auth/github/link', { method: 'DELETE' })
    queryClient.setQueryData(['auth', 'me'], updated)
    setLinkError(null)
    toast.success('已解除 GitHub 账号绑定')
  }

  return (
    <>
      <SectionCard
        title="GitHub 登录"
        description={
          github?.orgs.length
            ? `绑定后可直接使用 GitHub 登录（需为 ${github.orgs.join(' / ')} 组织成员）。`
            : '绑定后可直接使用 GitHub 账号免密登录。'
        }
      >
        <div className="card-body stack">
          {linkError && (
            <div className="form-error" role="alert">
              {linkError}
            </div>
          )}
          <div className="row row-between row-wrap" style={{ gap: 12 }}>
            <div className="row" style={{ gap: 10 }}>
              {linkedLogin ? (
                <>
                  <Pill tone="success" dot>
                    已绑定
                  </Pill>
                  <span className="mono">@{linkedLogin}</span>
                </>
              ) : (
                <span className="muted">当前账号尚未绑定 GitHub</span>
              )}
            </div>
            <div className="row">
              {linkedLogin ? (
                <Button
                  icon={<Unlink />}
                  disabled={!canUnlink}
                  title={canUnlink ? '解除绑定' : '当前账号未设置本地密码，无法解除 GitHub 绑定'}
                  onClick={() => setUnlinking(true)}
                >
                  解除绑定
                </Button>
              ) : (
                <a className="btn btn-primary" href="/api/v1/auth/github/link" style={{ textDecoration: 'none' }}>
                  <Link2 aria-hidden />
                  绑定 GitHub 账号
                </a>
              )}
            </div>
          </div>
          {linkedLogin && !canUnlink && (
            <div className="field-hint">此账号通过 GitHub 创建且未设置本地密码，暂不支持解除绑定。</div>
          )}
        </div>
      </SectionCard>
      <ConfirmDialog
        open={unlinking}
        onClose={() => setUnlinking(false)}
        onConfirm={confirmUnlink}
        title="解除 GitHub 绑定？"
        description={`解绑后将无法再通过 @${linkedLogin} 登录此账号，仍可使用用户名与密码登录。`}
        confirmLabel="解除绑定"
        danger
      />
    </>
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
