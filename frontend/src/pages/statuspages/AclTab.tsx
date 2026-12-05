import { useQuery } from '@tanstack/react-query'
import { Info } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import { useAuth } from '../../auth/AuthContext'
import { Button } from '../../components/Button'
import { Field } from '../../components/Field'
import { ErrorState, LoadingBlock } from '../../components/States'
import { ROLE_LABEL } from '../../lib/status'

function parseIds(raw: string): number[] | null {
  const parts = raw.split(/[\s,，]+/).filter(Boolean)
  const ids = parts.map(Number)
  return ids.every((id) => Number.isInteger(id) && id > 0) ? Array.from(new Set(ids)) : null
}

export function AclTab({ pageId, visibility, canWrite }: { pageId: number; visibility: string; canWrite: boolean }) {
  const { can } = useAuth()
  const canListUsers = can('user:write')
  const acl = useQuery({ queryKey: keys.statusPageSub(pageId, 'acl'), queryFn: ({ signal }) => fetchers.pageAcl(pageId, { signal }) })
  const users = useQuery({ queryKey: keys.admin('users'), queryFn: ({ signal }) => fetchers.users({ signal }), enabled: canListUsers })

  const [selected, setSelected] = useState<number[]>([])
  const [raw, setRaw] = useState('')
  useEffect(() => {
    if (!acl.data) return
    setSelected(acl.data.user_ids)
    setRaw(acl.data.user_ids.join(', '))
  }, [acl.data])

  const save = useAction((user_ids: number[]) => api<{ user_ids: number[] }>(`/api/v1/status-pages/${pageId}/acl`, { method: 'PUT', body: { user_ids } }), {
    invalidate: [keys.statusPageSub(pageId, 'acl')],
    success: '访问控制已保存',
    toastError: false,
  })

  if (acl.isPending) return <LoadingBlock />
  if (acl.isError) return <ErrorState error={acl.error} onRetry={() => void acl.refetch()} />

  const parsed = canListUsers ? selected : parseIds(raw)
  const dirty = parsed !== null && JSON.stringify([...parsed].sort()) !== JSON.stringify([...acl.data.user_ids].sort())
  const toggle = (id: number) => setSelected((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))

  return (
    <div className="card sp-settings">
      <div className="card-header">
        <div>
          <div className="card-title">访问控制</div>
          <div className="cell-sub">可见性为“受限”时，只有下列用户可以查看此状态页。</div>
        </div>
      </div>
      <div className="card-body stack">
        {visibility !== 'restricted' && (
          <div className="banner banner-info">
            <Info aria-hidden />
            <div>当前可见性不是“受限”，访问控制列表暂不生效。可在“设置”中修改可见性。</div>
          </div>
        )}
        {save.isError && <div className="form-error">{errorMessage(save.error)}</div>}
        {canListUsers ? (
          users.isPending ? (
            <LoadingBlock />
          ) : users.isError ? (
            <ErrorState error={users.error} onRetry={() => void users.refetch()} />
          ) : (
            <div className="sp-acl-list" role="group" aria-label="允许访问的用户">
              {users.data.map((user) => (
                <label key={user.id} className="sp-acl-item">
                  <input type="checkbox" disabled={!canWrite} checked={selected.includes(user.id)} onChange={() => toggle(user.id)} />
                  <span className="avatar">{user.username.slice(0, 1).toUpperCase()}</span>
                  <span style={{ minWidth: 0 }}>
                    <span className="truncate" style={{ display: 'block', fontWeight: 500 }}>
                      {user.username}
                    </span>
                    <span className="cell-sub">
                      {ROLE_LABEL[user.role] ?? user.role} · #{user.id}
                      {!user.is_active && ' · 已停用'}
                    </span>
                  </span>
                </label>
              ))}
            </div>
          )
        ) : (
          <Field
            label="用户 ID"
            htmlFor="acl-ids"
            hint="只有管理员可以读取用户列表，这里请直接填写用户 ID，用逗号分隔。"
            error={parsed === null ? '请输入以逗号分隔的正整数' : undefined}
          >
            <input id="acl-ids" className="input mono" disabled={!canWrite} value={raw} onChange={(e) => setRaw(e.target.value)} placeholder="例如 2, 5, 8" />
          </Field>
        )}
        {canWrite && (
          <div className="form-actions">
            <Button variant="primary" disabled={!dirty} loading={save.isPending} onClick={() => parsed && save.mutate(parsed)}>
              保存访问控制
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}
