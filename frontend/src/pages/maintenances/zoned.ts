/**
 * Wall-clock helpers for a specific IANA zone. Maintenance windows are
 * defined in the window's own timezone, not the browser's.
 */

function partsIn(ms: number, timeZone: string) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).formatToParts(new Date(ms))
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0)
  return { year: get('year'), month: get('month'), day: get('day'), hour: get('hour'), minute: get('minute'), second: get('second') }
}

function offsetMs(ms: number, timeZone: string): number {
  const p = partsIn(ms, timeZone)
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - Math.floor(ms / 1000) * 1000
}

export function isValidTimeZone(timeZone: string): boolean {
  try {
    new Intl.DateTimeFormat('en-US', { timeZone })
    return true
  } catch {
    return false
  }
}

/** `YYYY-MM-DDTHH:mm` wall time in `timeZone` → ISO UTC string. */
export function zonedInputToIso(value: string, timeZone: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value)
  if (!match) return null
  if (!isValidTimeZone(timeZone)) return new Date(value).toISOString()
  const [, y, mo, d, h, mi] = match.map(Number)
  const guess = Date.UTC(y, mo - 1, d, h, mi)
  let utc = guess - offsetMs(guess, timeZone)
  // Re-evaluate once in case the guess straddled a DST transition.
  utc = guess - offsetMs(utc, timeZone)
  return new Date(utc).toISOString()
}

/** ISO string → `YYYY-MM-DDTHH:mm` wall time in `timeZone`. */
export function isoToZonedInput(value: string | null | undefined, timeZone: string): string {
  if (!value) return ''
  const ms = new Date(value).getTime()
  if (Number.isNaN(ms)) return ''
  const p = isValidTimeZone(timeZone) ? partsIn(ms, timeZone) : partsIn(ms, Intl.DateTimeFormat().resolvedOptions().timeZone)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`
}
