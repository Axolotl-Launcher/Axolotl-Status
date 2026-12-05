import { useQuery } from '@tanstack/react-query'
import { KeyRound, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api, errorMessage } from '../../../api/client'
import { useAction } from '../../../api/hooks'
import { keys, fetchers } from '../../../api/queries'
import type { Probe } from '../../../api/types'
import { useAuth } from '../../../auth/AuthContext'
import { Button } from '../../../components/Button'
import { ConfirmDialog, Dialog } from '../../../components/Dialog'
import { Field } from '../../../components/Field'
import { SecretInput } from '../../../components/Secrets'
import { EmptyState, ErrorState, LoadingBlock } from '../../../components/States'
import { TimeAgo } from '../../../components/TimeAgo'

const KEY_PATTERN = /^[a-z0-9_]+$/

/** Keys the executors read, offered as suggestions per probe type. */
const SUGGESTED: Record<string, string[]> = {
  http: ['http_basic', 'http_bearer', 'oauth2_client_secret'],
  keyword: ['http_basic', 'http_bearer', 'oauth2_client_secret'],
  json_query: ['http_basic', 'http_bearer', 'oauth2_client_secret'],
  postgres: ['db_password'],
  mysql: ['db_password'],
  redis: ['db_password'],
}

export function SecretsTab({ probe }: { probe: Probe }) {
  const { can } = useAuth()
  const canWrite = can('secret:write') && !probe.archived_at
  const query = useQuery({ queryKey: keys.probeSub(probe.id, 'secrets'), queryFn: ({ signal }) => fetchers.secrets(probe.id, { signal }) })
  const [editing, setEditing] = useState<{ key: string; isNew: boolean } | null>(null)
  const [deleting, setDeleting] = useState<string | null>(null)

  const remove = useAction((key: string) => api(`/api/v1/probes/${probe.id}/secrets/${key}`, { method: 'DELETE' }), {
    invalidate: [keys.probeSub(probe.id, 'secrets')],
    success: '密钥已删除',
  })

  const suggestions = (SUGGESTED[probe.type] ?? []).filter((key) => !query.data?.some((s) => s.key === key))

  return (
    <div className="card card-flush">
      <div className="card-header">
        <div>
          <h3 className="card-title">密钥</h3>
          <p className="field-hint">密钥加密存储，只能写入、不能读取。执行时以环境变量或认证配置注入。</p>
        </div>
        {canWrite && (
          <Button size="sm" icon={<Plus />} onClick={() => setEditing({ key: '', isNew: true })}>
            添加密钥
          </Button>
        )}
      </div>
      {query.isPending ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.length === 0 ? (
        <EmptyState icon={<KeyRound />} title="还没有密钥" description={suggestions.length ? `此类型常用的密钥：${suggestions.join('、')}` : '脚本与认证所需的凭据存放在这里。'} />
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Key</th>
              <th style={{ width: 120 }}>值</th>
              <th style={{ width: 160 }}>最近轮换</th>
              {canWrite && <th style={{ width: 150 }} />}
            </tr>
          </thead>
          <tbody>
            {query.data.map((secret) => (
              <tr key={secret.key}>
                <td className="mono cell-main">{secret.key}</td>
                <td className="mono faint">••••••••</td>
                <td className="field-hint">
                  <TimeAgo value={secret.rotated_at} />
                </td>
                {canWrite && (
                  <td style={{ textAlign: 'right' }}>
                    <div className="row" style={{ justifyContent: 'flex-end', gap: 4 }}>
                      <Button size="sm" onClick={() => setEditing({ key: secret.key, isNew: false })}>
                        更新
                      </Button>
                      <Button size="sm" variant="ghost" iconOnly icon={<Trash2 />} aria-label={`删除 ${secret.key}`} onClick={() => setDeleting(secret.key)} />
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {editing && <SecretDialog probeId={probe.id} initialKey={editing.key} isNew={editing.isNew} suggestions={suggestions} onClose={() => setEditing(null)} />}
      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        title={`删除密钥 ${deleting ?? ''}？`}
        description="删除后依赖它的探测执行可能失败。此操作不可撤销。"
        confirmLabel="删除"
        danger
        onConfirm={() => remove.mutateAsync(deleting!)}
      />
    </div>
  )
}

function SecretDialog({ probeId, initialKey, isNew, suggestions, onClose }: { probeId: number; initialKey: string; isNew: boolean; suggestions: string[]; onClose: () => void }) {
  const [key, setKey] = useState(initialKey)
  const [value, setValue] = useState('')
  const [keyError, setKeyError] = useState<string | null>(null)
  const save = useAction(() => api(`/api/v1/probes/${probeId}/secrets/${key}`, { method: 'PUT', body: { value } }), {
    invalidate: [keys.probeSub(probeId, 'secrets')],
    success: isNew ? '密钥已添加' : '密钥已更新',
    toastError: false,
    onSuccess: onClose,
  })

  const submit = () => {
    if (!KEY_PATTERN.test(key)) {
      setKeyError('只能包含小写字母、数字和下划线')
      return
    }
    if (!value) return
    setKeyError(null)
    save.mutate()
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={isNew ? '添加密钥' : `更新密钥 ${initialKey}`}
      description="提交后无法再查看明文。"
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!value || !key}>
            保存
          </Button>
        </>
      }
    >
      {save.isError && <div className="form-error">{errorMessage(save.error)}</div>}
      <Field label="Key" htmlFor="secret-key" required error={keyError ?? undefined} hint="小写字母、数字、下划线">
        <input id="secret-key" className="input mono" value={key} disabled={!isNew} list="secret-suggestions" autoFocus={isNew} aria-invalid={!!keyError} onChange={(e) => setKey(e.target.value.trim())} />
        <datalist id="secret-suggestions">
          {suggestions.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      </Field>
      <Field label="值" htmlFor="secret-value" required>
        <SecretInput id="secret-value" value={value} autoFocus={!isNew} onChange={(e) => setValue(e.target.value)} />
      </Field>
    </Dialog>
  )
}
