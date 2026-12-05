import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { Maintenance, MaintenanceStrategy } from '../../api/types'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Field } from '../../components/Field'
import { browserTimeZone } from '../../lib/format'
import { STRATEGY_LABEL, WEEKDAYS } from './schedule'
import { isoToZonedInput, isValidTimeZone, zonedInputToIso } from './zoned'

interface FormState {
  name: string
  strategy: MaintenanceStrategy
  timezone: string
  durationMinutes: string
  start: string
  end: string
  cron_expr: string
  interval_days: string
  weekdays: number[]
  day_of_month: string
  auto_end_after_successes: string
  active: boolean
  probes: number[]
}

function toForm(item: Maintenance | null): FormState {
  const timezone = item?.timezone || browserTimeZone()
  return {
    name: item?.name ?? '',
    strategy: item?.strategy ?? 'single',
    timezone,
    durationMinutes: item?.duration_seconds ? String(Math.round(item.duration_seconds / 60)) : '60',
    start: isoToZonedInput(item?.start_at, timezone),
    end: isoToZonedInput(item?.end_at, timezone),
    cron_expr: item?.cron_expr ?? '',
    interval_days: item?.interval_days ? String(item.interval_days) : '7',
    weekdays: Array.isArray(item?.weekdays) ? (item.weekdays as number[]) : [],
    day_of_month: item?.day_of_month ? String(item.day_of_month) : '1',
    auto_end_after_successes: String(item?.auto_end_after_successes ?? 0),
    active: item?.active ?? true,
    probes: item?.probes ?? [],
  }
}

const RECURRING: MaintenanceStrategy[] = ['recurring-interval', 'recurring-weekday', 'recurring-day-of-month']

/** Client-side required fields per strategy, mirroring engine/maintenance.py. */
function validate(form: FormState): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!form.name.trim()) errors.name = '请填写名称'
  if (!isValidTimeZone(form.timezone)) errors.timezone = '不是有效的 IANA 时区，例如 Asia/Shanghai'
  const needsDuration = form.strategy === 'cron' || RECURRING.includes(form.strategy)
  if (needsDuration && !(Number(form.durationMinutes) > 0)) errors.duration = '时长必须大于 0'
  if (form.strategy === 'single') {
    if (!form.start) errors.start = '请填写开始时间'
    if (!form.end) errors.end = '请填写结束时间'
  }
  if (form.start && form.end && form.end <= form.start) errors.end = '结束时间必须晚于开始时间'
  if (RECURRING.includes(form.strategy) && !form.start) errors.start = '请填写首次开始时间'
  if (form.strategy === 'cron' && !form.cron_expr.trim()) errors.cron_expr = '请填写 cron 表达式'
  if (form.strategy === 'recurring-interval' && !(Number(form.interval_days) >= 1)) errors.interval_days = '间隔至少 1 天'
  if (form.strategy === 'recurring-weekday' && form.weekdays.length === 0) errors.weekdays = '至少选择一天'
  const dom = Number(form.day_of_month)
  if (form.strategy === 'recurring-day-of-month' && !(dom >= 1 && dom <= 31)) errors.day_of_month = '请填写 1–31'
  return errors
}

function toBody(form: FormState) {
  const tz = form.timezone
  const durationSeconds = Math.round(Number(form.durationMinutes) * 60) || 0
  const body: Record<string, unknown> = {
    name: form.name.trim(),
    strategy: form.strategy,
    timezone: tz,
    active: form.active,
    probes: form.probes,
    auto_end_after_successes: Number(form.auto_end_after_successes) || 0,
    start_at: form.start ? zonedInputToIso(form.start, tz) : null,
    end_at: form.end ? zonedInputToIso(form.end, tz) : null,
    duration_seconds: form.strategy === 'single' || form.strategy === 'manual' ? 0 : durationSeconds,
    cron_expr: form.strategy === 'cron' ? form.cron_expr.trim() : '',
    interval_days: form.strategy === 'recurring-interval' ? Number(form.interval_days) : null,
    weekdays: form.strategy === 'recurring-weekday' ? [...form.weekdays].sort() : [],
    day_of_month: form.strategy === 'recurring-day-of-month' ? Number(form.day_of_month) : null,
  }
  return body
}

export function MaintenanceDialog({ open, item, onClose }: { open: boolean; item: Maintenance | null; onClose: () => void }) {
  const [form, setForm] = useState<FormState>(() => toForm(item))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [probeFilter, setProbeFilter] = useState('')

  useEffect(() => {
    if (open) {
      setForm(toForm(item))
      setErrors({})
      setError(null)
      setProbeFilter('')
    }
  }, [open, item])

  const probes = useQuery({ queryKey: [...keys.probes, 'all'], queryFn: ({ signal }) => fetchers.allProbes({ signal }), enabled: open, staleTime: 60_000 })
  const visibleProbes = useMemo(() => {
    const q = probeFilter.trim().toLowerCase()
    return (probes.data ?? []).filter((probe) => !q || probe.name.toLowerCase().includes(q))
  }, [probes.data, probeFilter])

  const save = useAction(
    (body: Record<string, unknown>) =>
      item
        ? api<Maintenance>(`/api/v1/maintenances/${item.id}`, { method: 'PATCH', body })
        : api<Maintenance>('/api/v1/maintenances', { method: 'POST', body }),
    { invalidate: [keys.maintenances, keys.statusBar], success: item ? '维护窗口已更新' : '维护窗口已创建', toastError: false, onSuccess: onClose },
  )

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((prev) => ({ ...prev, [key]: value }))

  const submit = async () => {
    const found = validate(form)
    setErrors(found)
    setError(null)
    if (Object.keys(found).length) return
    try {
      await save.mutateAsync(toBody(form))
    } catch (err) {
      if (err instanceof ApiError) {
        const fields = err.fieldErrors()
        setErrors({ ...fields, start: fields.start_at ?? '', end: fields.end_at ?? '', duration: fields.duration_seconds ?? '' })
      }
      setError(errorMessage(err))
    }
  }

  const s = form.strategy
  const tzHint = `按维护时区 ${form.timezone} 填写`
  const showDuration = s === 'cron' || RECURRING.includes(s)

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title={item ? '编辑维护窗口' : '新建维护窗口'}
      description="维护期间关联探测的失败不计入故障与可用率。"
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            {item ? '保存' : '创建'}
          </Button>
        </>
      }
    >
      {error && <div className="form-error">{error}</div>}
      <div className="form-grid">
        <Field label="名称" htmlFor="mt-name" required error={errors.name} className="span-2">
          <input id="mt-name" className="input" value={form.name} onChange={(e) => set('name', e.target.value)} placeholder="例如：数据库例行维护" />
        </Field>
        <Field label="策略" htmlFor="mt-strategy">
          <select id="mt-strategy" className="select" value={s} onChange={(e) => set('strategy', e.target.value as MaintenanceStrategy)}>
            {(Object.keys(STRATEGY_LABEL) as MaintenanceStrategy[]).map((key) => (
              <option key={key} value={key}>
                {STRATEGY_LABEL[key]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="时区" htmlFor="mt-tz" error={errors.timezone} hint="IANA 时区名">
          <input id="mt-tz" className="input mono" value={form.timezone} onChange={(e) => set('timezone', e.target.value)} />
        </Field>

        {s === 'manual' && (
          <p className="field-hint span-2">手动窗口：填写开始时间后生效；结束时间留空表示一直持续到手动结束（也可在列表中直接开始 / 结束）。</p>
        )}

        {s === 'cron' && (
          <Field label="Cron 表达式" htmlFor="mt-cron" required error={errors.cron_expr} hint="五段式，按维护时区解释，例如 0 2 * * 6 表示每周六 02:00" className="span-2">
            <input id="mt-cron" className="input mono" value={form.cron_expr} onChange={(e) => set('cron_expr', e.target.value)} placeholder="0 2 * * 6" />
          </Field>
        )}

        {s === 'recurring-interval' && (
          <Field label="间隔天数" htmlFor="mt-interval" required error={errors.interval_days}>
            <input id="mt-interval" type="number" min={1} className="input" value={form.interval_days} onChange={(e) => set('interval_days', e.target.value)} />
          </Field>
        )}

        {s === 'recurring-day-of-month' && (
          <Field label="每月几号" htmlFor="mt-dom" required error={errors.day_of_month}>
            <input id="mt-dom" type="number" min={1} max={31} className="input" value={form.day_of_month} onChange={(e) => set('day_of_month', e.target.value)} />
          </Field>
        )}

        {s === 'recurring-weekday' && (
          <div className="field span-2">
            <span className="field-label">
              星期<span className="req">*</span>
            </span>
            <div className="weekday-picker" role="group" aria-label="星期">
              {WEEKDAYS.map((label, index) => (
                <button
                  key={label}
                  type="button"
                  aria-pressed={form.weekdays.includes(index)}
                  onClick={() => set('weekdays', form.weekdays.includes(index) ? form.weekdays.filter((d) => d !== index) : [...form.weekdays, index])}
                >
                  {label}
                </button>
              ))}
            </div>
            {errors.weekdays && <span className="field-error">{errors.weekdays}</span>}
          </div>
        )}

        {s !== 'cron' && (
          <Field
            label={RECURRING.includes(s) ? '首次开始时间' : '开始时间'}
            htmlFor="mt-start"
            required={s === 'single' || RECURRING.includes(s)}
            error={errors.start}
            hint={RECURRING.includes(s) && s !== 'recurring-interval' ? `每次窗口的开始时刻取这里的时间，${tzHint}` : tzHint}
          >
            <input id="mt-start" type="datetime-local" className="input" value={form.start} onChange={(e) => set('start', e.target.value)} />
          </Field>
        )}
        <Field
          label={s === 'single' || s === 'manual' ? '结束时间' : '整体截止时间'}
          htmlFor="mt-end"
          required={s === 'single'}
          error={errors.end}
          hint={s === 'single' ? tzHint : '可选，留空表示长期有效'}
        >
          <input id="mt-end" type="datetime-local" className="input" value={form.end} onChange={(e) => set('end', e.target.value)} />
        </Field>

        {showDuration && (
          <Field label="每次时长（分钟）" htmlFor="mt-duration" required error={errors.duration}>
            <input id="mt-duration" type="number" min={1} className="input" value={form.durationMinutes} onChange={(e) => set('durationMinutes', e.target.value)} />
          </Field>
        )}
        <Field label="连续成功后提前结束" htmlFor="mt-autoend" hint="维护期间探测连续成功 N 次后自动结束，0 表示不自动结束">
          <input id="mt-autoend" type="number" min={0} className="input" value={form.auto_end_after_successes} onChange={(e) => set('auto_end_after_successes', e.target.value)} />
        </Field>
        <div className="field span-2">
          <label className="checkbox">
            <input type="checkbox" checked={form.active} onChange={(e) => set('active', e.target.checked)} />
            启用此维护窗口
          </label>
        </div>

        <div className="field span-2">
          <span className="field-label">
            关联探测 <span className="faint">（已选 {form.probes.length}）</span>
          </span>
          <div className="probe-pick">
            <div className="search-input probe-pick-search">
              <Search aria-hidden />
              <input className="input" placeholder="筛选探测…" aria-label="筛选探测" value={probeFilter} onChange={(e) => setProbeFilter(e.target.value)} />
            </div>
            <ul className="probe-pick-list">
              {probes.isPending ? (
                <li className="field-hint">加载探测…</li>
              ) : visibleProbes.length === 0 ? (
                <li className="field-hint">没有匹配的探测</li>
              ) : (
                visibleProbes.map((probe) => (
                  <li key={probe.id}>
                    <label className="checkbox">
                      <input
                        type="checkbox"
                        checked={form.probes.includes(probe.id)}
                        onChange={() => set('probes', form.probes.includes(probe.id) ? form.probes.filter((id) => id !== probe.id) : [...form.probes, probe.id])}
                      />
                      <span className="truncate">{probe.name}</span>
                    </label>
                  </li>
                ))
              )}
            </ul>
          </div>
        </div>
      </div>
    </Dialog>
  )
}
