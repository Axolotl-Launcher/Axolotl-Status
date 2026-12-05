import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { keys } from '../../api/queries'
import type { Probe, PushTokenRotated, TestRun } from '../../api/types'
import { Button } from '../../components/Button'
import { CodeView } from '../../components/CodeView'
import { Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { CopyOnceField } from '../../components/Secrets'
import { Pill } from '../../components/StatusPill'
import { formatDateTime } from '../../lib/format'
import { PushUsage } from './PushUsage'

const RUNNING = new Set(['pending', 'running'])

/** Starts a test run when opened and polls it until the worker finishes. */
export function TestRunDialog({ probeId, open, onClose }: { probeId: number; open: boolean; onClose: () => void }) {
  const [requestId, setRequestId] = useState<number | null>(null)
  const [startError, setStartError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    let cancelled = false
    setRequestId(null)
    setStartError(null)
    api<TestRun>(`/api/v1/probes/${probeId}/test-run`, { method: 'POST' })
      .then((run) => !cancelled && setRequestId(run.request_id))
      .catch((error) => !cancelled && setStartError(errorMessage(error)))
    return () => {
      cancelled = true
    }
  }, [open, probeId])

  const run = useQuery({
    queryKey: keys.probeSub(probeId, 'test-run', { requestId }),
    queryFn: ({ signal }) => api<TestRun>(`/api/v1/probes/${probeId}/test-run/${requestId}`, { signal }),
    enabled: open && requestId !== null,
    refetchInterval: (query) => (query.state.data && !RUNNING.has(query.state.data.status) ? false : 1500),
    // Keep polling even if the tab loses focus briefly: the user is waiting on this dialog.
    refetchIntervalInBackground: true,
  })

  const status = run.data?.status ?? 'pending'
  const done = run.data && !RUNNING.has(status)

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="测试运行"
      description="由探测节点按当前配置执行一次，不写入心跳、不影响状态。"
      size="lg"
      footer={<Button onClick={onClose}>关闭</Button>}
    >
      {startError ? (
        <div className="form-error">{startError}</div>
      ) : !done ? (
        <div className="row muted" style={{ fontSize: 13 }}>
          <span className="spinner" aria-hidden />
          {requestId === null ? '正在提交…' : status === 'running' ? '节点正在执行…' : '已排队，等待探测节点领取…'}
        </div>
      ) : (
        <div className="stack stack-sm">
          <div className="row">
            <Pill tone={status === 'done' ? 'success' : 'danger'} dot>
              {status === 'done' ? '执行完成' : '执行失败'}
            </Pill>
            <span className="field-hint">完成于 {formatDateTime(run.data?.finished_at, undefined, true)}</span>
          </div>
          <CodeView source={JSON.stringify(run.data?.result ?? {}, null, 2)} />
        </div>
      )}
    </Dialog>
  )
}

export function ManualStatusDialog({ probeId, open, onClose }: { probeId: number; open: boolean; onClose: () => void }) {
  const [status, setStatus] = useState<'up' | 'down' | 'pending'>('up')
  const [note, setNote] = useState('')
  const save = useAction(() => api<Probe>(`/api/v1/probes/${probeId}/manual-status`, { method: 'POST', body: { status, note } }), {
    invalidate: [keys.probes, keys.statusBar],
    success: '状态已更新',
    toastError: false,
    onSuccess: () => {
      setNote('')
      onClose()
    },
  })
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="设置手动状态"
      onSubmit={() => save.mutate()}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            保存
          </Button>
        </>
      }
    >
      {save.isError && <div className="form-error">{errorMessage(save.error)}</div>}
      <Field label="状态" htmlFor="manual-status">
        <select id="manual-status" className="select" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
          <option value="up">正常</option>
          <option value="down">故障</option>
          <option value="pending">确认中</option>
        </select>
      </Field>
      <Field label="说明" htmlFor="manual-note" hint="会记录在心跳消息中">
        <textarea id="manual-note" className="textarea" value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </Dialog>
  )
}

export function RotatePushTokenDialog({ probeId, open, onClose }: { probeId: number; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [rotated, setRotated] = useState<PushTokenRotated | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const close = () => {
    // The plaintext token is dropped here and never shown again.
    setRotated(null)
    setError(null)
    onClose()
  }

  const rotate = async () => {
    setBusy(true)
    setError(null)
    try {
      setRotated(await api<PushTokenRotated>(`/api/v1/probes/${probeId}/push-token/rotate`, { method: 'POST' }))
      await queryClient.invalidateQueries({ queryKey: keys.probe(probeId) })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      title={rotated ? '新的 Push Token' : '轮换 Push Token？'}
      description={rotated ? undefined : '旧 Token 会立即失效，使用旧 Token 的上报将被拒绝，直到外部任务换成新 Token。'}
      size={rotated ? 'lg' : 'md'}
      footer={
        rotated ? (
          <Button variant="primary" onClick={close}>
            我已保存
          </Button>
        ) : (
          <>
            <Button onClick={close}>取消</Button>
            <Button variant="danger" loading={busy} onClick={rotate}>
              轮换
            </Button>
          </>
        )
      }
    >
      {error && <div className="form-error">{error}</div>}
      {rotated && (
        <>
          <CopyOnceField label="Push Token" value={rotated.push_token} />
          <PushUsage token={rotated.push_token} />
        </>
      )}
    </Dialog>
  )
}
