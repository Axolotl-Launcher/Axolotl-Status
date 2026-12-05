import { useQuery } from '@tanstack/react-query'
import { Eraser, History } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { CleanupLog, RetentionConfig } from '../../api/types'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { Pill } from '../../components/StatusPill'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { useToast } from '../../components/Toast'
import { formatDateTime } from '../../lib/format'
import { Clip, SectionCard } from './shared'

const settingsKey = keys.admin('settings')
const logsKey = keys.admin('cleanup-logs')

type RetentionField = 'heartbeat_days' | 'rollup_minute_days' | 'rollup_hour_days' | 'rollup_day_days' | 'artifact_days'

const FIELDS: Array<{ key: RetentionField; label: string; hint: string; max: number }> = [
  { key: 'heartbeat_days', label: '原始心跳', hint: '逐条心跳记录，按分区整天删除。', max: 3650 },
  { key: 'rollup_minute_days', label: '分钟聚合', hint: '延迟曲线的分钟粒度，最长 30 天。', max: 30 },
  { key: 'rollup_hour_days', label: '小时聚合', hint: '最长 730 天。', max: 730 },
  { key: 'rollup_day_days', label: '天聚合', hint: '长期可用率与趋势。', max: 3650 },
  { key: 'artifact_days', label: '探测产物', hint: '响应体、截图等文件。', max: 3650 },
]

export function RetentionSection() {
  return (
    <div className="stack">
      <RetentionForm />
      <CleanupLogs />
    </div>
  )
}

function RetentionForm() {
  const toast = useToast()
  const settings = useQuery({ queryKey: settingsKey, queryFn: ({ signal }) => fetchers.settings({ signal }) })
  const [values, setValues] = useState<Record<RetentionField, string> | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const save = useAction((body: Partial<Record<RetentionField, number>>) => api<RetentionConfig>('/api/v1/admin/settings', { method: 'PATCH', body }), {
    invalidate: [settingsKey],
    toastError: false,
  })

  useEffect(() => {
    if (settings.data && !values) {
      const data = settings.data
      setValues(Object.fromEntries(FIELDS.map((f) => [f.key, String(data[f.key] ?? '')])) as Record<RetentionField, string>)
    }
  }, [settings.data, values])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!values) return
    setErrors({})
    try {
      const saved = await save.mutateAsync(Object.fromEntries(FIELDS.map((f) => [f.key, Number(values[f.key])])))
      setValues(Object.fromEntries(FIELDS.map((f) => [f.key, String(saved[f.key] ?? '')])) as Record<RetentionField, string>)
      toast.success('保留策略已保存')
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_error') setErrors(err.fieldErrors())
      else toast.error(err)
    }
  }

  return (
    <SectionCard title="数据保留" description={settings.data ? `超过保留期的数据由每日清理任务删除。最后修改于 ${formatDateTime(settings.data.updated_at)}。` : '超过保留期的数据由每日清理任务删除。'}>
      {settings.isPending || !values ? (
        settings.isError ? <ErrorState error={settings.error} onRetry={() => settings.refetch()} /> : <LoadingBlock />
      ) : (
        <form className="card-body stack" onSubmit={submit}>
          <div className="form-grid form-grid-3">
            {FIELDS.map((field) => (
              <Field key={field.key} label={`${field.label}（天）`} htmlFor={`ret-${field.key}`} required error={errors[field.key]} hint={field.hint}>
                <input
                  id={`ret-${field.key}`}
                  className="input tabular"
                  type="number"
                  min={1}
                  max={field.max}
                  required
                  value={values[field.key]}
                  onChange={(e) => setValues((prev) => (prev ? { ...prev, [field.key]: e.target.value } : prev))}
                  aria-invalid={!!errors[field.key]}
                />
              </Field>
            ))}
          </div>
          <div>
            <Button type="submit" variant="primary" loading={save.isPending}>
              保存
            </Button>
          </div>
        </form>
      )}
    </SectionCard>
  )
}

function CleanupLogs() {
  const toast = useToast()
  const logs = useQuery({ queryKey: logsKey, queryFn: ({ signal }) => fetchers.cleanupLogs({ signal }) })
  const [confirming, setConfirming] = useState(false)
  const run = useAction(() => api<CleanupLog>('/api/v1/admin/cleanup/run', { method: 'POST' }), { invalidate: [logsKey], toastError: false })

  const start = async () => {
    try {
      const log = await run.mutateAsync()
      toast.success(log.status === 'success' ? `清理完成，影响 ${log.rows_affected} 行` : '清理已执行，但有错误，请查看日志')
    } catch (err) {
      if (err instanceof ApiError && err.code === 'conflict') throw new Error('清理已在运行，请稍后再试')
      throw new Error(errorMessage(err))
    }
  }

  const list = (value: unknown) => (Array.isArray(value) && value.length ? value.join(', ') : '')

  return (
    <SectionCard
      flush
      title="清理日志"
      description="最近 200 次清理记录。"
      actions={
        <Button icon={<Eraser />} onClick={() => setConfirming(true)}>
          立即清理
        </Button>
      }
    >
      {logs.isPending ? (
        <LoadingBlock />
      ) : logs.isError ? (
        <ErrorState error={logs.error} onRetry={() => logs.refetch()} />
      ) : logs.data.length === 0 ? (
        <EmptyState icon={<History />} title="还没有清理记录" description="housekeeping 进程每天自动执行清理，也可以手动触发。" />
      ) : (
        <div className="table-wrap settings-table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>开始时间</th>
                <th>类型</th>
                <th>结果</th>
                <th className="num">耗时</th>
                <th>数据范围</th>
                <th className="num">影响行数</th>
                <th>分区</th>
                <th>触发</th>
              </tr>
            </thead>
            <tbody>
              {logs.data.map((log) => (
                <tr key={log.id}>
                  <td className="nowrap">{formatDateTime(log.started_at, undefined, true)}</td>
                  <td>{log.kind}</td>
                  <td>
                    {log.status === 'success' ? (
                      <Pill tone="success" dot>成功</Pill>
                    ) : (
                      <span title={log.error}>
                        <Pill tone="danger" dot>失败</Pill>
                      </span>
                    )}
                  </td>
                  <td className="num">{log.duration_ms} ms</td>
                  <td className="nowrap cell-sub">{log.range_from || log.range_to ? `${formatDateTime(log.range_from)} → ${formatDateTime(log.range_to)}` : '—'}</td>
                  <td className="num">{log.rows_affected}</td>
                  <td className="cell-sub">
                    {list(log.partitions_dropped) ? <Clip text={`删除 ${list(log.partitions_dropped)}`} max={160} /> : null}
                    {list(log.partitions_skipped) ? <Clip text={`跳过 ${list(log.partitions_skipped)}`} max={160} /> : null}
                    {!list(log.partitions_dropped) && !list(log.partitions_skipped) && <span className="faint">—</span>}
                    {log.error && (
                      <div className="field-error">
                        <Clip text={log.error} max={160} />
                      </div>
                    )}
                  </td>
                  <td>{log.triggered_by === 'manual' ? '手动' : log.triggered_by === 'schedule' ? '定时' : log.triggered_by}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ConfirmDialog
        open={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={start}
        title="立即执行数据清理？"
        description="将按当前保留策略删除过期的心跳、聚合数据与产物，删除后无法恢复。"
        confirmLabel="开始清理"
        danger
      />
    </SectionCard>
  )
}
