import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { api, errorMessage } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { BrandLogo } from '../components/BrandLogo'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { ThemeToggle } from '../components/ThemeToggle'

interface AuthProviders {
  github: {
    enabled: boolean
    orgs: string[]
  }
}

const OAUTH_ERROR_MESSAGE: Record<string, string> = {
  access_denied: '已取消 GitHub 授权登录。',
  invalid_state: 'GitHub 登录状态已过期或校验失败，请重试。',
  org_required: '你的 GitHub 账号不属于允许登入的 Organization 成员。',
  account_disabled: '该账号已被管理员停用，无法登录。',
  not_configured: '服务端尚未配置 GitHub OAuth。',
  exchange_failed: 'GitHub 授权凭证交换失败，请稍后重试。',
  github_error: '无法连接 GitHub 验证身份，请稍后重试。',
}

function GitHubIcon() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden>
      <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.56 0-.28-.01-1.02-.02-2-3.2.7-3.88-1.54-3.88-1.54-.52-1.33-1.28-1.69-1.28-1.69-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.1 11.1 0 0 1 5.79 0c2.21-1.49 3.18-1.18 3.18-1.18.63 1.59.23 2.76.11 3.05.74.8 1.19 1.83 1.19 3.09 0 4.42-2.69 5.39-5.26 5.68.41.36.78 1.07.78 2.15 0 1.55-.01 2.8-.01 3.18 0 .31.21.68.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z" />
    </svg>
  )
}

function safeNext(raw: string | null): string {
  // Only same-app paths; never an absolute URL from the query string.
  if (!raw || !raw.startsWith('/') || raw.startsWith('//') || raw.startsWith('/login')) return '/app'
  return raw
}

export function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const oauthError = params.get('oauth_error')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const providers = useQuery({
    queryKey: ['auth', 'providers'],
    queryFn: ({ signal }) => api<AuthProviders>('/api/v1/auth/providers', { anonymous: true, signal }),
    staleTime: 60_000,
    retry: false,
  })

  if (user) return <Navigate to={next} replace />

  const displayError = error ?? (oauthError ? (OAUTH_ERROR_MESSAGE[oauthError] ?? 'GitHub 登录失败，请重试。') : null)
  const github = providers.data?.github

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(username, password)
      navigate(next, { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <form className="login-card card" onSubmit={submit}>
        <div className="row" style={{ gap: 10, marginBottom: 24 }}>
          <BrandLogo className="workspace-logo" />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="workspace-name">Axolotl Status</div>
            <div className="workspace-sub">登录到监测与事故管理</div>
          </div>
          <ThemeToggle />
        </div>
        <div className="stack">
          {displayError && (
            <div className="form-error" role="alert">
              {displayError}
            </div>
          )}
          <Field label="用户名" htmlFor="login-username">
            <input id="login-username" className="input" autoComplete="username" autoFocus required value={username} onChange={(e) => setUsername(e.target.value)} />
          </Field>
          <Field label="密码" htmlFor="login-password">
            <input id="login-password" className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary" loading={busy} style={{ width: '100%', height: 38 }}>
            登录
          </Button>
          {github?.enabled && (
            <>
              <div className="login-divider">
                <span>或</span>
              </div>
              <a className="btn login-oauth-btn" href={`/api/v1/auth/github/start?next=${encodeURIComponent(next)}`}>
                <GitHubIcon />
                使用 GitHub 登录
              </a>
              {github.orgs.length > 0 && (
                <div className="login-oauth-hint">仅限 {github.orgs.join(' / ')} 组织成员</div>
              )}
            </>
          )}
        </div>
      </form>
    </div>
  )
}
