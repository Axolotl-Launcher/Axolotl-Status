import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, BellRing, CircleHelp, RefreshCw, SearchX, ServerCrash } from 'lucide-react'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { api, ApiError, errorMessage } from '../../api/client'
import { POLL } from '../../api/hooks'
import { keys } from '../../api/queries'
import type { PageSnapshot } from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { StatusPageView } from './StatusPageView'
import { PoweredBy } from '../../components/BrandLogo'
import { ThemeToggle } from '../../components/ThemeToggle'

const DEFAULT_STATUS_SLUG: string = import.meta.env.VITE_DEFAULT_STATUS_SLUG || 'public'

export function PublicStatusPage() {
  // The site root renders the default page; /status/:slug renders any public page.
  const { slug = DEFAULT_STATUS_SLUG } = useParams()
  const query = useQuery({
    queryKey: keys.publicPage(slug),
    queryFn: ({ signal }) => api<PageSnapshot>(`/api/public/v1/pages/${encodeURIComponent(slug)}`, { anonymous: true, signal }),
    refetchInterval: POLL.publicPage,
    retry: (count, error) => {
      if (error instanceof ApiError && (error.status === 404 || error.code === 'snapshot_unavailable')) return false
      return count < 2
    },
  })

  const snapshot = query.data
  useEffect(() => {
    document.title = snapshot ? `${snapshot.page.name} · 服务状态` : '服务状态'
  }, [snapshot])

  if (query.isPending) {
    return (
      <PublicFrame>
        <div className="loading-block" role="status">
          <span className="spinner" aria-hidden />
          正在获取状态…
        </div>
      </PublicFrame>
    )
  }

  if (!snapshot) return <PublicFailure error={query.error} onRetry={() => void query.refetch()} retrying={query.isFetching} />

  // A refresh failed after a successful load: keep the last data but say so.
  const refreshFailed = query.isError ? (
    <div className="pub-notice" role="status">
      <AlertTriangle aria-hidden />
      <span>暂时无法刷新状态，以下为 {formatDateTime(snapshot.generated_at, snapshot.page.timezone || undefined, true)} 的数据。</span>
    </div>
  ) : null

  const headerAction = (
    <div className="pub-header-actions">
      <ThemeToggle className="pub-btn pub-btn-secondary pub-btn-icon" />
      {snapshot.page.allow_subscriptions !== false && <SubscribeButton slug={slug} />}
    </div>
  )

  return (
    <PublicFrame>
      <StatusPageView snapshot={snapshot} notice={refreshFailed} headerAction={headerAction} />
    </PublicFrame>
  )
}

function PublicFrame({ children }: { children: ReactNode }) {
  return (
    <div className="pub-frame">
      <div className="pub-container">{children}</div>
    </div>
  )
}

/** Errors never fall back to "all systems operational". */
function PublicFailure({ error, onRetry, retrying }: { error: unknown; onRetry: () => void; retrying: boolean }) {
  let icon = <AlertTriangle />
  let title = '无法加载状态页'
  let desc: ReactNode = '暂时无法获取服务状态，这不代表服务正常或异常。请稍后刷新重试。'
  let retry = true
  if (error instanceof ApiError && error.code === 'snapshot_unavailable') {
    icon = <ServerCrash />
    title = '状态页暂不可用'
    desc = '状态数据尚未生成或暂时无法读取，当前无法确认服务状态。请稍后再来查看。'
  } else if (error instanceof ApiError && error.status === 404) {
    icon = <SearchX />
    title = '状态页不存在'
    desc = '找不到这个状态页，请检查链接是否正确。'
    retry = false
  }
  return (
    <PublicFrame>
      <div className="pub-failure">
        <div className="pub-failure-icon">{icon}</div>
        <h1 className="pub-failure-title">{title}</h1>
        <p className="pub-failure-desc">{desc}</p>
        {retry && (
          <div className="pub-failure-state">
            <CircleHelp size={14} aria-hidden />
            服务状态：未知
          </div>
        )}
        {retry && (
          <button type="button" className="pub-btn pub-btn-secondary" disabled={retrying} onClick={onRetry}>
            {retrying ? <span className="spinner" aria-hidden /> : <RefreshCw aria-hidden />}
            重新加载
          </button>
        )}
      </div>
      <p className="pub-footer">
        <PoweredBy />
      </p>
    </PublicFrame>
  )
}

function SubscribeButton({ slug }: { slug: string }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="pub-subscribe">
      <button type="button" className="pub-btn" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <BellRing aria-hidden />
        订阅更新
      </button>
      {open && <SubscribeForm slug={slug} />}
    </div>
  )
}

function subscribeError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'invalid_state') return '这个状态页目前不接受订阅。'
    if (error.status === 409 || error.code === 'conflict') return '这个邮箱已经订阅过了。'
    if (error.code === 'throttled') return error.retryAfter ? `操作过于频繁，请 ${error.retryAfter} 秒后再试。` : '操作过于频繁，请稍后再试。'
    if (error.code === 'validation_error') return '请输入有效的邮箱地址。'
    if (error.status === 404) return '这个状态页不接受订阅。'
  }
  return errorMessage(error)
}

function SubscribeForm({ slug }: { slug: string }) {
  const [email, setEmail] = useState('')
  const mutation = useMutation({
    mutationFn: (value: string) => api<void>(`/api/public/v1/pages/${encodeURIComponent(slug)}/subscribers`, { method: 'POST', body: { email: value }, anonymous: true }),
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    mutation.mutate(email.trim())
  }

  if (mutation.isSuccess) {
    return (
      <div className="pub-subscribe-panel" role="status">
        <div className="pub-subscribe-title">请查收确认邮件</div>
        <p className="muted">我们已向 {mutation.variables} 发送确认邮件，点击邮件中的链接后即可收到事故与维护通知。</p>
      </div>
    )
  }

  return (
    <form className="pub-subscribe-panel" onSubmit={submit}>
      <label className="pub-subscribe-title" htmlFor="pub-subscribe-email">
        通过邮件接收状态更新
      </label>
      <p className="muted">发生事故或计划维护时，我们会发送邮件通知。</p>
      <div className="row">
        <input
          id="pub-subscribe-email"
          className="input"
          type="email"
          required
          placeholder="you@example.com"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-invalid={mutation.isError || undefined}
        />
        <button type="submit" className="pub-btn" disabled={mutation.isPending}>
          {mutation.isPending && <span className="spinner" aria-hidden />}
          订阅
        </button>
      </div>
      {mutation.isError && (
        <div className="field-error" role="alert">
          {subscribeError(mutation.error)}
        </div>
      )}
    </form>
  )
}
