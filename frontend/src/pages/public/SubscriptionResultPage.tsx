import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, XCircle } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router'
import { api, ApiError } from '../../api/client'

interface Props {
  kind: 'confirm' | 'unsubscribe'
}

interface Result {
  ok: boolean
  page?: string
  email?: string
}

function failureText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404) return '找不到对应的订阅，它可能已被删除。'
    if (error.code === 'validation_error') return '链接无效或已过期。确认链接 3 天内有效，请重新订阅。'
    if (error.code === 'throttled') return '操作过于频繁，请稍后再试。'
  }
  return '暂时无法完成操作，请稍后重试。'
}

export function SubscriptionResultPage({ kind }: Props) {
  const { token = '' } = useParams()
  const query = useQuery({
    queryKey: ['public', 'subscription', kind, token],
    queryFn: () => api<Result>(`/api/public/v1/subscriptions/${kind}/${encodeURIComponent(token)}`, { anonymous: true }),
    retry: false,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  })

  useEffect(() => {
    document.title = kind === 'confirm' ? '确认订阅' : '退订'
  }, [kind])

  const success = query.data?.ok
  return (
    <div className="pub-frame">
      <div className="pub-container">
        <div className="pub-failure">
          {query.isPending ? (
            <div className="loading-block" role="status">
              <span className="spinner" aria-hidden />
              {kind === 'confirm' ? '正在确认订阅…' : '正在退订…'}
            </div>
          ) : success ? (
            <>
              <div className="pub-failure-icon is-success">
                <CheckCircle2 />
              </div>
              <h1 className="pub-failure-title">{kind === 'confirm' ? '订阅已确认' : '已退订'}</h1>
              <p className="pub-failure-desc">
                {kind === 'confirm'
                  ? `${query.data?.email ?? '你的邮箱'} 将收到这个状态页的事故与维护通知。`
                  : '你将不再收到这个状态页的邮件通知。'}
              </p>
              {query.data?.page && (
                <Link className="pub-btn pub-btn-secondary" to={`/status/${query.data.page}`}>
                  查看状态页
                </Link>
              )}
            </>
          ) : (
            <>
              <div className="pub-failure-icon is-danger">
                <XCircle />
              </div>
              <h1 className="pub-failure-title">{kind === 'confirm' ? '无法确认订阅' : '无法退订'}</h1>
              <p className="pub-failure-desc">{failureText(query.error)}</p>
            </>
          )}
        </div>
        <p className="pub-footer">
          <span className="pub-powered">
            Powered by <b>Axolotl Status</b>
          </span>
        </p>
      </div>
    </div>
  )
}
