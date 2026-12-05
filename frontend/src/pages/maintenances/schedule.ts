import type { Maintenance, MaintenanceStrategy } from '../../api/types'
import { formatDuration } from '../../lib/format'
import { isoToZonedInput } from './zoned'

export const STRATEGY_LABEL: Record<MaintenanceStrategy, string> = {
  manual: '手动',
  single: '单次',
  cron: 'Cron',
  'recurring-interval': '按间隔天数重复',
  'recurring-weekday': '每周重复',
  'recurring-day-of-month': '每月重复',
}

/** Index 0 = Monday, matching Python's `weekday()`. */
export const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

function wall(value: string | null | undefined, tz: string): string {
  return isoToZonedInput(value, tz).replace('T', ' ')
}

function clock(value: string | null | undefined, tz: string): string {
  return isoToZonedInput(value, tz).slice(11)
}

/** Human-readable schedule in the window's own timezone. */
export function describeSchedule(item: Maintenance): string {
  const tz = item.timezone || 'UTC'
  switch (item.strategy) {
    case 'manual':
      if (!item.start_at) return '未开始'
      return item.end_at ? `${wall(item.start_at, tz)} → ${wall(item.end_at, tz)}` : `自 ${wall(item.start_at, tz)} 起，直到手动结束`
    case 'single':
      return `${wall(item.start_at, tz) || '—'} → ${wall(item.end_at, tz) || '—'}`
    case 'cron':
      return `cron: ${item.cron_expr || '—'}`
    case 'recurring-interval':
      return `每 ${item.interval_days ?? '?'} 天，自 ${wall(item.start_at, tz) || '—'}`
    case 'recurring-weekday': {
      const days = Array.isArray(item.weekdays) ? (item.weekdays as number[]) : []
      return `每${days.length ? [...days].sort().map((d) => WEEKDAYS[d] ?? d).join('、') : '（未选择）'} ${clock(item.start_at, tz)}`
    }
    case 'recurring-day-of-month':
      return `每月 ${item.day_of_month ?? '?'} 日 ${clock(item.start_at, tz)}`
    default:
      return '—'
  }
}

export function describeDuration(item: Maintenance): string {
  if (item.strategy === 'single' || item.strategy === 'manual') {
    if (item.start_at && item.end_at) return formatDuration((new Date(item.end_at).getTime() - new Date(item.start_at).getTime()) / 1000)
    return '—'
  }
  return item.duration_seconds ? formatDuration(item.duration_seconds) : '—'
}
