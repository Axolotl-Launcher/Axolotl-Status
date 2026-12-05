import { useEffect, useState } from 'react'
import { formatDateTime, formatRelative } from '../lib/format'

let listeners = new Set<() => void>()
let timer: ReturnType<typeof setInterval> | null = null

/** Shared 15s clock so every relative timestamp re-renders together. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const tick = () => setNow(Date.now())
    listeners.add(tick)
    if (!timer) timer = setInterval(() => listeners.forEach((fn) => fn()), 15000)
    return () => {
      listeners.delete(tick)
      if (listeners.size === 0 && timer) {
        clearInterval(timer)
        timer = null
        listeners = new Set()
      }
    }
  }, [])
  return now
}

export function TimeAgo({ value, timeZone }: { value: string | null | undefined; timeZone?: string }) {
  const now = useNow()
  if (!value) return <span className="faint">—</span>
  return (
    <time dateTime={value} title={formatDateTime(value, timeZone, true)} className="nowrap">
      {formatRelative(value, now)}
    </time>
  )
}
