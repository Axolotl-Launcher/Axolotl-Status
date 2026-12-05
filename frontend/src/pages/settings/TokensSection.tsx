import { useQuery } from '@tanstack/react-query'
import { KeyRound, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { APIToken, APITokenIssued } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog, Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { CopyOnceField } from '../../components/Secrets'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { TimeAgo } from '../../components/TimeAgo'
import { formatDateTime, fromLocalInput } from '../../lib/format'
import { Clip, SectionCard } from './shared'

function scopesOf(token: APIToken): string[] {
  return Array.isArray(token.scopes) ? (token.scopes as string[]) : []
}

export function TokensSection() {
  const tokens = useQuery({ queryKey: keys.tokens, queryFn: ({ signal }) => fetchers.tokens({ signal }) })
  const [creating, setCreating] = useState(false)
  const [revoking, setRevoking] = useState<APIToken | null>(null)
  const revoke = useAction((id: number) => api(`/api/v1/auth/tokens/${id}`, { method: 'DELETE' }), { invalidate: [keys.tokens], success: 'Token 已撤销', toastError: false })

  return (
    <>
      <SectionCard
        flush
        title="API Token"
        description={
          <>
            供脚本与 CLI 使用，请求头携带 <code className="mono">Authorization: Token &lt;key&gt;</code>。写操作需要 write 权限范围，且仍受你的角色限制。
          </>
        }
        actions={
          <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
            创建 Token
          </Button>
        }
      >
        {tokens.isPending ? (
          <LoadingBlock />
        ) : tokens.isError ? (
          <ErrorState error={tokens.error} onRetry={() => tokens.refetch()} />
        ) : tokens.data.length === 0 ? (
          <EmptyState icon={<KeyRound />} title="还没有 API Token" description="创建后密钥只显示一次，请立即保存。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>前缀</th>
                  <th>权限范围</th>
                  <th>状态</th>
                  <th>过期时间</th>
                  <th>最后使用</th>
                  <th>创建时间</th>
                  <th aria-label="操作" />
                </tr>
              </thead>
              <tbody>
                {tokens.data.map((token) => {
                  const expired = !!token.expires_at && new Date(token.expires_at).getTime() <= Date.now()
                  return (
                    <tr key={token.id}>
                      <td className="cell-main">
                        <Clip text={token.name} max={140} />
                      </td>
                      <td>
                        <code className="mono">{token.token_prefix}…</code>
                      </td>
                      <td>
                        <div className="row" style={{ gap: 4 }}>
                          {scopesOf(token).map((scope) => (
                            <span key={scope} className="tag-chip">
                              {scope}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td>{token.revoked_at ? <Pill tone="neutral">已撤销</Pill> : expired ? <Pill tone="warning">已过期</Pill> : <Pill tone="success" dot>有效</Pill>}</td>
                      <td className="nowrap">{token.expires_at ? formatDateTime(token.expires_at) : <span className="faint">永不过期</span>}</td>
                      <td>
                        <TimeAgo value={token.last_used_at} />
                      </td>
                      <td className="nowrap">{formatDateTime(token.created_at)}</td>
                      <td className="num">
                        <Button size="sm" variant="ghost" icon={<Trash2 />} onClick={() => setRevoking(token)}>
                          撤销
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
      <CreateTokenDialog open={creating} onClose={() => setCreating(false)} />
      <ConfirmDialog
        open={!!revoking}
        onClose={() => setRevoking(null)}
        onConfirm={() => revoke.mutateAsync(revoking!.id)}
        title={`撤销 Token「${revoking?.name ?? ''}」？`}
        description="撤销后使用该 Token 的脚本会立即失效，此操作不可恢复。"
        confirmLabel="撤销"
        danger
      />
    </>
  )
}

function CreateTokenDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [name, setName] = useState('')
  const [scopes, setScopes] = useState<string[]>(['read'])
  const [expires, setExpires] = useState('')
  const [issued, setIssued] = useState<APITokenIssued | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const create = useAction((body: { name: string; scopes: string[]; expires_at: string | null }) => api<APITokenIssued>('/api/v1/auth/tokens', { method: 'POST', body }), {
    invalidate: [keys.tokens],
    toastError: false,
  })

  // Dropping the issued token on close guarantees the key is shown only once.
  const close = () => {
    setIssued(null)
    setName('')
    setScopes(['read'])
    setExpires('')
    setErrors({})
    setFormError(null)
    onClose()
  }

  const submit = async () => {
    setErrors({})
    setFormError(null)
    if (scopes.length === 0) {
      setErrors({ scopes: '至少选择一个权限范围' })
      return
    }
    try {
      const token = await create.mutateAsync({ name: name.trim(), scopes, expires_at: fromLocalInput(expires) })
      setIssued(token)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error') setErrors(err.fieldErrors())
      else setFormError(errorMessage(err))
    }
  }

  const toggle = (scope: string) => setScopes((prev) => (prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope]))

  if (issued) {
    return (
      <Dialog open={open} onClose={close} title="Token 已创建" footer={<Button variant="primary" onClick={close}>我已保存，关闭</Button>}>
        <CopyOnceField label={`「${issued.name}」的密钥`} value={issued.key} />
        <div className="field-hint">
          使用方式：<code className="mono">Authorization: Token {issued.token_prefix}…</code>
        </div>
      </Dialog>
    )
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      title="创建 API Token"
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
      <Field label="名称" htmlFor="token-name" required error={errors.name} hint="用于识别用途，例如 deploy-script。">
        <input id="token-name" className="input" required maxLength={64} autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-invalid={!!errors.name} />
      </Field>
      <Field label="权限范围" required error={errors.scopes}>
        <div className="row" style={{ gap: 16 }}>
          <label className="checkbox">
            <input type="checkbox" checked={scopes.includes('read')} onChange={() => toggle('read')} />
            read（读取）
          </label>
          <label className="checkbox">
            <input type="checkbox" checked={scopes.includes('write')} onChange={() => toggle('write')} />
            write（写入）
          </label>
        </div>
      </Field>
      <Field label="过期时间" htmlFor="token-expires" error={errors.expires_at} hint="留空表示永不过期。">
        <input id="token-expires" className="input" type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} />
      </Field>
    </Dialog>
  )
}
