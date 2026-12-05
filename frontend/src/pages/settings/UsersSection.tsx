import { useQuery } from '@tanstack/react-query'
import { Plus, Users } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { AdminUser, Role } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { TimeAgo } from '../../components/TimeAgo'
import { ROLE_LABEL } from '../../lib/status'
import { SectionCard } from './shared'

const ROLES: Role[] = ['admin', 'editor', 'viewer']
const usersKey = keys.admin('users')

export function UsersSection() {
  const { user: me } = useAuth()
  const users = useQuery({ queryKey: usersKey, queryFn: ({ signal }) => fetchers.users({ signal }) })
  const [creating, setCreating] = useState(false)
  const update = useAction(({ id, body }: { id: number; body: { role?: Role; is_active?: boolean } }) => api<AdminUser>(`/api/v1/admin/users/${id}`, { method: 'PATCH', body }), {
    invalidate: [usersKey],
    success: '用户已更新',
  })

  return (
    <>
      <SectionCard
        flush
        title="用户"
        description="管理员拥有全部权限；编辑者可维护探测、事故与状态页；只读用户只能查看。"
        actions={
          <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
            添加用户
          </Button>
        }
      >
        {users.isPending ? (
          <LoadingBlock />
        ) : users.isError ? (
          <ErrorState error={users.error} onRetry={() => users.refetch()} />
        ) : users.data.length === 0 ? (
          <EmptyState icon={<Users />} title="没有用户" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>用户名</th>
                  <th>邮箱</th>
                  <th>角色</th>
                  <th>状态</th>
                  <th>最后登录</th>
                  <th className="num">操作</th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((user) => {
                  const self = user.id === me?.id
                  const busy = update.isPending && update.variables?.id === user.id
                  return (
                    <tr key={user.id}>
                      <td className="cell-main">
                        {user.username}
                        {self && <span className="faint" style={{ marginLeft: 6, fontWeight: 400 }}>（你）</span>}
                      </td>
                      <td className="truncate" style={{ maxWidth: 220 }} title={user.email}>
                        {user.email || <span className="faint">—</span>}
                      </td>
                      <td>
                        <select
                          className="select settings-inline-select"
                          aria-label={`${user.username} 的角色`}
                          value={user.role}
                          disabled={self || busy}
                          title={self ? '不能修改自己的角色' : undefined}
                          onChange={(e) => update.mutate({ id: user.id, body: { role: e.target.value as Role } })}
                        >
                          {ROLES.map((role) => (
                            <option key={role} value={role}>
                              {ROLE_LABEL[role]}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td>{user.is_active ? <Pill tone="success" dot>启用</Pill> : <Pill tone="neutral">已停用</Pill>}</td>
                      <td>
                        <TimeAgo value={user.last_login} />
                      </td>
                      <td className="num">
                        <Button
                          size="sm"
                          disabled={self}
                          loading={busy}
                          title={self ? '不能停用自己' : undefined}
                          onClick={() => update.mutate({ id: user.id, body: { is_active: !user.is_active } })}
                        >
                          {user.is_active ? '停用' : '启用'}
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
      <CreateUserDialog open={creating} onClose={() => setCreating(false)} />
    </>
  )
}

function CreateUserDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const empty = { username: '', email: '', password: '', role: 'viewer' as Role }
  const [form, setForm] = useState(empty)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const create = useAction((body: typeof empty) => api<AdminUser>('/api/v1/admin/users', { method: 'POST', body }), {
    invalidate: [usersKey],
    success: (user) => `已创建用户 ${user.username}`,
    toastError: false,
  })

  const close = () => {
    setForm(empty)
    setErrors({})
    setFormError(null)
    onClose()
  }

  const submit = async () => {
    setErrors({})
    setFormError(null)
    try {
      await create.mutateAsync({ ...form, username: form.username.trim(), email: form.email.trim() })
      close()
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error' && Object.keys(err.fieldErrors()).length) setErrors(err.fieldErrors())
      else setFormError(errorMessage(err))
    }
  }

  const set = (key: keyof typeof empty) => (value: string) => setForm((prev) => ({ ...prev, [key]: value }))

  return (
    <Dialog
      open={open}
      onClose={close}
      title="添加用户"
      onSubmit={submit}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button type="submit" variant="primary" loading={create.isPending}>
            创建
          </Button>
        </>
      }
    >
      {formError && <div className="form-error">{formError}</div>}
      <Field label="用户名" htmlFor="user-name" required error={errors.username}>
        <input id="user-name" className="input" required autoFocus autoComplete="off" value={form.username} onChange={(e) => set('username')(e.target.value)} aria-invalid={!!errors.username} />
      </Field>
      <Field label="邮箱" htmlFor="user-email" required error={errors.email}>
        <input id="user-email" className="input" type="email" required value={form.email} onChange={(e) => set('email')(e.target.value)} aria-invalid={!!errors.email} />
      </Field>
      <Field label="初始密码" htmlFor="user-password" required error={errors.password} hint="请通过安全渠道告知对方，并提醒其登录后修改。">
        <input id="user-password" className="input" type="password" required autoComplete="new-password" value={form.password} onChange={(e) => set('password')(e.target.value)} aria-invalid={!!errors.password} />
      </Field>
      <Field label="角色" htmlFor="user-role" required error={errors.role}>
        <select id="user-role" className="select" value={form.role} onChange={(e) => set('role')(e.target.value)}>
          {ROLES.map((role) => (
            <option key={role} value={role}>
              {ROLE_LABEL[role]}
            </option>
          ))}
        </select>
      </Field>
    </Dialog>
  )
}
