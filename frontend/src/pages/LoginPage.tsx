import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { errorMessage } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { BrandLogo } from '../components/BrandLogo'
import { ThemeToggle } from '../components/ThemeToggle'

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
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (user) return <Navigate to={next} replace />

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
          {error && (
            <div className="form-error" role="alert">
              {error}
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
        </div>
      </form>
    </div>
  )
}
