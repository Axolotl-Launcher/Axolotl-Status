import { useQuery } from '@tanstack/react-query'
import { BellRing, Pencil, Plus, Radio, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Channel, ChannelProbe } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog, Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { ActionMenu } from '../../components/Menu'
import { SecretInput } from '../../components/Secrets'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { Clip, SectionCard } from './shared'

const channelsKey = keys.admin('channels')
const TYPE_LABEL: Record<string, string> = { email: '邮件', webhook: 'Webhook' }

export function ChannelsSection() {
  const channels = useQuery({ queryKey: channelsKey, queryFn: ({ signal }) => fetchers.channels({ signal }) })
  const [editing, setEditing] = useState<Channel | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Channel | null>(null)
  const [subscriptions, setSubscriptions] = useState<Channel | null>(null)
  const remove = useAction((id: number) => api(`/api/v1/admin/notification-channels/${id}`, { method: 'DELETE' }), {
    invalidate: [channelsKey],
    success: '渠道已删除',
    toastError: false,
  })

  return (
    <>
      <SectionCard
        flush
        title="通知渠道"
        description="Episode 打开、恢复或抖动时，按订阅关系向渠道发送通知。"
        actions={
          <Button variant="primary" icon={<Plus />} onClick={() => setEditing('new')}>
            添加渠道
          </Button>
        }
      >
        {channels.isPending ? (
          <LoadingBlock />
        ) : channels.isError ? (
          <ErrorState error={channels.error} onRetry={() => channels.refetch()} />
        ) : channels.data.length === 0 ? (
          <EmptyState icon={<BellRing />} title="还没有通知渠道" description="添加邮件或 Webhook 渠道后，再为它订阅需要关注的探测。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>类型</th>
                  <th>目标</th>
                  <th>密钥</th>
                  <th>状态</th>
                  <th className="num">操作</th>
                </tr>
              </thead>
              <tbody>
                {channels.data.map((channel) => (
                  <tr key={channel.id}>
                    <td className="cell-main">
                      <Clip text={channel.name} max={140} />
                    </td>
                    <td>
                      <span className="tag-chip">{TYPE_LABEL[channel.type] ?? channel.type}</span>
                    </td>
                    <td>
                      <Clip text={channel.target} max={170} mono />
                    </td>
                    <td className="nowrap">{channel.has_secret ? <span className="muted">已设置</span> : <span className="faint">—</span>}</td>
                    <td>{channel.enabled ? <Pill tone="success" dot>启用</Pill> : <Pill tone="neutral">已停用</Pill>}</td>
                    <td className="num">
                      <div className="row" style={{ justifyContent: 'flex-end' }}>
                        <Button size="sm" icon={<Radio />} onClick={() => setSubscriptions(channel)}>
                          订阅
                        </Button>
                        <ActionMenu
                          actions={[
                            { label: '编辑', icon: <Pencil />, onSelect: () => setEditing(channel) },
                            'sep',
                            { label: '删除', icon: <Trash2 />, danger: true, onSelect: () => setDeleting(channel) },
                          ]}
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
      <ChannelDialog key={editing === 'new' ? 'new' : (editing?.id ?? 'none')} channel={editing} onClose={() => setEditing(null)} />
      <SubscriptionsDialog channel={subscriptions} onClose={() => setSubscriptions(null)} />
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => remove.mutateAsync(deleting!.id)}
        title={`删除渠道「${deleting?.name ?? ''}」？`}
        description="渠道的探测订阅会一并删除，待发送的通知将不再投递。"
        confirmLabel="删除"
        danger
      />
    </>
  )
}

function ChannelDialog({ channel, onClose }: { channel: Channel | 'new' | null; onClose: () => void }) {
  const existing = channel && channel !== 'new' ? channel : null
  const [name, setName] = useState(existing?.name ?? '')
  const [type, setType] = useState<Channel['type']>(existing?.type ?? 'webhook')
  const [target, setTarget] = useState(existing?.target ?? '')
  const [secret, setSecret] = useState('')
  const [enabled, setEnabled] = useState(existing?.enabled ?? true)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  const save = useAction(
    (body: Record<string, unknown>) =>
      existing
        ? api<Channel>(`/api/v1/admin/notification-channels/${existing.id}`, { method: 'PATCH', body })
        : api<Channel>('/api/v1/admin/notification-channels', { method: 'POST', body }),
    { invalidate: [channelsKey], success: existing ? '渠道已更新' : '渠道已创建', toastError: false },
  )

  const submit = async () => {
    setErrors({})
    setFormError(null)
    const body: Record<string, unknown> = { name: name.trim(), type, target: target.trim(), enabled }
    // Secret is write-only. On edit an empty field keeps the stored value (partial update skips it).
    if (secret || !existing) body.secret = secret
    try {
      await save.mutateAsync(body)
      onClose()
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error' && Object.keys(err.fieldErrors()).length) setErrors(err.fieldErrors())
      else setFormError(errorMessage(err))
    }
  }

  return (
    <Dialog
      open={channel !== null}
      onClose={onClose}
      title={existing ? '编辑通知渠道' : '添加通知渠道'}
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            保存
          </Button>
        </>
      }
    >
      {formError && <div className="form-error">{formError}</div>}
      <Field label="名称" htmlFor="ch-name" required error={errors.name}>
        <input id="ch-name" className="input" required autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-invalid={!!errors.name} />
      </Field>
      <Field label="类型" htmlFor="ch-type" required error={errors.type}>
        <select id="ch-type" className="select" value={type} onChange={(e) => setType(e.target.value as Channel['type'])}>
          <option value="webhook">Webhook</option>
          <option value="email">邮件</option>
        </select>
      </Field>
      <Field
        label={type === 'email' ? '收件邮箱' : 'Webhook URL'}
        htmlFor="ch-target"
        required
        error={errors.target}
        hint={type === 'email' ? '支持多个邮箱，用英文逗号、分号或空格分隔。' : '通知以 JSON POST 到该地址；设置密钥后附带 HMAC-SHA256 签名。'}
      >
        <input
          id="ch-target"
          className="input mono"
          required
          type={type === 'webhook' ? 'url' : 'text'}
          placeholder={type === 'email' ? 'oncall@example.com, ops@example.com' : 'https://hooks.example.com/axolotl'}
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          aria-invalid={!!errors.target}
        />
      </Field>
      <Field
        label="签名密钥"
        htmlFor="ch-secret"
        error={errors.secret}
        hint={existing ? (existing.has_secret ? '已设置密钥。留空表示不修改。' : '当前未设置。留空表示不设置。') : '可选。用于 Webhook 请求签名，保存后不可再查看。'}
      >
        <SecretInput id="ch-secret" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder={existing?.has_secret ? '••••••••' : ''} />
      </Field>
      <label className="checkbox">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        启用此渠道
      </label>
    </Dialog>
  )
}

function SubscriptionsDialog({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const id = channel?.id ?? 0
  const subsKey = keys.admin('channel-probes', { id })
  // This endpoint returns a plain list, not a paginated envelope.
  const subs = useQuery({
    queryKey: subsKey,
    queryFn: ({ signal }) => fetchers.channelProbes(id, { signal }),
    enabled: !!channel,
  })
  const probes = useQuery({ queryKey: [...keys.probes, 'all'], queryFn: ({ signal }) => fetchers.allProbes({ signal }), enabled: !!channel })
  const [probeId, setProbeId] = useState('')
  const [flags, setFlags] = useState({ on_open: true, on_close: true, on_flapping: false })

  const subscribe = useAction(
    (body: { probe_id: number; on_open: boolean; on_close: boolean; on_flapping: boolean }) =>
      api<ChannelProbe>(`/api/v1/admin/notification-channels/${id}/probes/subscribe`, { method: 'POST', body }),
    { invalidate: [subsKey], success: '已添加订阅', onSuccess: () => setProbeId('') },
  )
  const unsubscribe = useAction((probe: number) => api(`/api/v1/admin/notification-channels/${id}/probes/${probe}`, { method: 'DELETE' }), {
    invalidate: [subsKey],
    success: '已取消订阅',
  })

  const subscribed = new Set((subs.data ?? []).map((item) => item.probe))
  const available = (probes.data ?? []).filter((probe) => !subscribed.has(probe.id))
  const yes = (value: boolean | undefined) => (value ? <Pill tone="success">是</Pill> : <span className="faint">否</span>)

  return (
    <Dialog open={!!channel} onClose={onClose} size="lg" title={`「${channel?.name ?? ''}」订阅的探测`} description="对应事件发生时向该渠道发送通知。" footer={<Button onClick={onClose}>完成</Button>}>
      <form
        className="settings-subscribe"
        onSubmit={(event) => {
          event.preventDefault()
          if (probeId) subscribe.mutate({ probe_id: Number(probeId), ...flags })
        }}
      >
        <select className="select" aria-label="选择探测" value={probeId} onChange={(e) => setProbeId(e.target.value)} disabled={probes.isPending}>
          <option value="">{probes.isPending ? '加载探测…' : '选择要订阅的探测'}</option>
          {available.map((probe) => (
            <option key={probe.id} value={probe.id}>
              {probe.name}
            </option>
          ))}
        </select>
        <label className="checkbox">
          <input type="checkbox" checked={flags.on_open} onChange={(e) => setFlags((f) => ({ ...f, on_open: e.target.checked }))} />
          故障
        </label>
        <label className="checkbox">
          <input type="checkbox" checked={flags.on_close} onChange={(e) => setFlags((f) => ({ ...f, on_close: e.target.checked }))} />
          恢复
        </label>
        <label className="checkbox">
          <input type="checkbox" checked={flags.on_flapping} onChange={(e) => setFlags((f) => ({ ...f, on_flapping: e.target.checked }))} />
          抖动
        </label>
        <Button type="submit" variant="primary" icon={<Plus />} disabled={!probeId} loading={subscribe.isPending}>
          订阅
        </Button>
      </form>
      <div className="card card-flush">
        {subs.isPending ? (
          <LoadingBlock />
        ) : subs.isError ? (
          <ErrorState error={subs.error} onRetry={() => subs.refetch()} />
        ) : subs.data.length === 0 ? (
          <EmptyState icon={<Radio />} title="还没有订阅任何探测" />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>探测</th>
                <th>故障</th>
                <th>恢复</th>
                <th>抖动</th>
                <th aria-label="操作" />
              </tr>
            </thead>
            <tbody>
              {subs.data.map((item) => (
                <tr key={item.id}>
                  <td className="cell-main">
                    <Clip text={item.probe_name} max={280} />
                  </td>
                  <td>{yes(item.on_open)}</td>
                  <td>{yes(item.on_close)}</td>
                  <td>{yes(item.on_flapping)}</td>
                  <td className="num">
                    <Button size="sm" variant="ghost" icon={<Trash2 />} loading={unsubscribe.isPending && unsubscribe.variables === item.probe} onClick={() => unsubscribe.mutate(item.probe)}>
                      取消订阅
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Dialog>
  )
}
