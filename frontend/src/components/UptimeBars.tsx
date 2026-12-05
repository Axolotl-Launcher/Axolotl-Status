import type { UptimeBar } from '../api/types'
import { formatDate } from '../lib/format'
import { barClass } from '../lib/status'

/** Daily uptime bars; days without data are hatched grey, never green. */
export function UptimeBars({ bars, timeZone }: { bars: UptimeBar[]; timeZone?: string }) {
  if (bars.length === 0) return null
  return (
    <div>
      <div className="uptime-bars" role="list" aria-label={`最近 ${bars.length} 天可用率`}>
        {bars.map((bar) => {
          const label = `${formatDate(`${bar.date}T12:00:00Z`, timeZone)} · ${bar.availability.value === null ? '无数据' : bar.availability.display}${bar.incidents ? ' · 有事故' : ''}`
          return <div key={bar.date} role="listitem" className={`uptime-bar ${barClass(bar.availability.value)}`} title={label} aria-label={label} />
        })}
      </div>
      <div className="uptime-legend">
        <span>{bars.length} 天前</span>
        <span>今天</span>
      </div>
    </div>
  )
}
