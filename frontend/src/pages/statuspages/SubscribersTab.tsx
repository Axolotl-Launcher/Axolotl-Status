import { useQuery } from '@tanstack/react-query'
import { Mail, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Subscriber } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { TimeAgo } from '../../components/TimeAgo'
import { fieldErrorsOf } from './PageForm'

function subscriberState(sub: Subscriber) {
  if (sub.unsubscribed_at) return <Pill tone="neutral">已退订</Pill>
  if (sub.confirmed_at) return <Pill tone="success" dot>已确认</Pill>
  return <Pill tone="warning">待确认</Pill>
}

export function SubscribersTab({ pageId, canWrite }: { pageId: number; canWrite: boolean }) {
  const subs = useQuery({ queryKey: keys.statusPageSub(pageId, 'subscribers'), queryFn: ({ signal }) => fetchers.pageSubscribers(pageId, { signal }) })
  const [email, setEmail] = useState('')
  const [removing, setRemoving] = useState<Subscriber | null>(null)

  const add = useAction((value: string) => api<Subscriber>(`/api/v1/status-pages/${pageId}/subscribers/add`, { method: 'POST', body: { email: value } }), {
    invalidate: [keys.statusPageSub(pageId, 'subscribers')],
    success: '已添加订阅者',
    toastError: false,
    onSuccess: () => setEmail(''),
  })
  const remove = useAction((id: number) => api<void>(`/api/v1/status-pages/${pageId}/subscribers/${id}`, { method: 'DELETE' }), {
    invalidate: [keys.statusPageSub(pageId, 'subscribers')],
    success: '已移除订阅者',
  })

  const addError = add.isError ? (fieldErrorsOf(add.error).email?.includes('Already') ? '该邮箱已在订阅列表中' : errorMessage(add.error)) : null
  const submit = (event: FormEvent) => {
    event.preventDefault()
    add.mutate(email.trim())
  }

  const list = subs.data ?? []
  const active = list.filter((sub) => sub.confirmed_at && !sub.unsubscribed_at).length

  return (
    <div className="stack">
      {canWrite && (
        <form className="card card-body" onSubmit={submit}>
          <div className="card-title" style={{ marginBottom: 4 }}>
            手动添加订阅者
          </div>
          <p className="cell-sub" style={{ marginBottom: 12 }}>
            手动添加的邮箱视为已确认，不会发送确认邮件。公开页上的订阅需要用户自行完成邮件确认。
          </p>
          <div className="row" style={{ alignItems: 'flex-start' }}>
            <div className="field" style={{ flex: 1, maxWidth: 360 }}>
              <input
                className="input"
                type="email"
                required
                placeholder="name@example.com"
                aria-label="订阅邮箱"
                value={email}
                onChange={(e) => (setEmail(e.target.value), add.reset())}
                aria-invalid={!!addError || undefined}
              />
              {addError && <span className="field-error">{addError}</span>}
            </div>
            <Button type="submit" icon={<Plus />} loading={add.isPending}>
              添加
            </Button>
          </div>
        </form>
      )}
      <div className="card card-flush">
        <div className="card-header">
          <div className="card-title">订阅者</div>
          <span className="cell-sub tabular">
            {active} 个有效 / 共 {list.length} 个
          </span>
        </div>
        {subs.isPending ? (
          <LoadingBlock />
        ) : subs.isError ? (
          <ErrorState error={subs.error} onRetry={() => void subs.refetch()} />
        ) : list.length === 0 ? (
          <EmptyState icon={<Mail />} title="还没有订阅者" description="用户可在公开状态页通过邮件订阅事故与维护通知。订阅是整页级的。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>邮箱</th>
                  <th>状态</th>
                  <th className="num">退信次数</th>
                  <th>订阅时间</th>
                  <th aria-label="操作" />
                </tr>
              </thead>
              <tbody>
                {list.map((sub) => (
                  <tr key={sub.id}>
                    <td className="cell-main">{sub.email}</td>
                    <td>{subscriberState(sub)}</td>
                    <td className="num">{sub.bounce_count > 0 ? <span style={{ color: 'var(--danger)' }}>{sub.bounce_count}</span> : 0}</td>
                    <td className="muted">
                      <TimeAgo value={sub.created_at} />
                    </td>
                    <td className="num" style={{ width: 56 }}>
                      {canWrite && <Button size="sm" variant="ghost" iconOnly icon={<Trash2 />} aria-label={`移除 ${sub.email}`} onClick={() => setRemoving(sub)} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <ConfirmDialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        onConfirm={() => remove.mutateAsync(removing!.id)}
        title="移除订阅者"
        description={removing ? `${removing.email} 将不再收到此状态页的通知。` : undefined}
        confirmLabel="移除"
        danger
      />
    </div>
  )
}
