import { useEffect, useMemo, useRef, useState } from 'react'
import type { LatencyBucket } from '../../../api/types'
import { formatDateTime, formatMs } from '../../../lib/format'

/** Two series on one ms axis; colors validated (dataviz validator, light surface). */
const SERIES = [
  { key: 'avg', label: '平均', color: 'var(--brand)' },
  { key: 'p95', label: 'p95', color: '#f47230' },
] as const

type SeriesKey = (typeof SERIES)[number]['key']

const PAD = { top: 12, right: 16, bottom: 28, left: 52 }
const HEIGHT = 280
const TOOLTIP_W = 200

function niceMax(value: number): number {
  if (value <= 0) return 10
  const exp = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 2.5, 5, 10].find((s) => s * exp >= value / 4) ?? 10
  return Math.ceil(value / (step * exp)) * step * exp
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!ref.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}

/** Split a series into continuous runs so missing buckets render as gaps, not interpolated lines. */
function segments(points: Array<{ x: number; y: number | null }>): Array<Array<{ x: number; y: number }>> {
  const out: Array<Array<{ x: number; y: number }>> = []
  let current: Array<{ x: number; y: number }> = []
  for (const p of points) {
    if (p.y === null) {
      if (current.length) out.push(current)
      current = []
    } else current.push({ x: p.x, y: p.y })
  }
  if (current.length) out.push(current)
  return out
}

export function LatencyChart({ buckets, from, to }: { buckets: LatencyBucket[]; from: string; to: string }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)

  const t0 = new Date(from).getTime()
  const t1 = new Date(to).getTime()
  const plotW = Math.max(0, width - PAD.left - PAD.right)
  const plotH = HEIGHT - PAD.top - PAD.bottom

  const data = useMemo(() => buckets.map((b) => ({ ...b, t: new Date(b.bucket).getTime() })), [buckets])
  const yMax = niceMax(Math.max(0, ...data.flatMap((d) => [d.avg ?? 0, d.p95 ?? 0])))
  const x = (t: number) => PAD.left + (t1 === t0 ? plotW / 2 : ((t - t0) / (t1 - t0)) * plotW)
  const y = (v: number) => PAD.top + plotH - (v / yMax) * plotH

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax)
  const spanMs = t1 - t0
  const xTicks = Array.from({ length: 6 }, (_, i) => t0 + (spanMs * i) / 5)
  const xLabel = (t: number) => {
    const iso = new Date(t).toISOString()
    const full = formatDateTime(iso)
    return spanMs <= 2 * 86_400_000 ? full.slice(11) : full.slice(5, 10)
  }

  const onMove = (event: React.PointerEvent<SVGRectElement>) => {
    if (!data.length) return
    const rect = event.currentTarget.getBoundingClientRect()
    const px = event.clientX - rect.left + PAD.left
    let best = 0
    let bestDist = Infinity
    data.forEach((d, i) => {
      const dist = Math.abs(x(d.t) - px)
      if (dist < bestDist) {
        bestDist = dist
        best = i
      }
    })
    setHover(best)
  }

  const active = hover !== null ? data[hover] : null
  const latest = [...data].reverse().find((d) => d.avg !== null || d.p95 !== null)

  return (
    <div className="latency-chart">
      <div className="chart-legend" aria-hidden>
        {SERIES.map((s) => (
          <span key={s.key} className="chart-legend-item">
            <i style={{ background: s.color }} />
            {s.label}
            <b className="tabular">{formatMs((active ?? latest)?.[s.key as SeriesKey] ?? null)}</b>
          </span>
        ))}
        <span className="field-hint">{active ? formatDateTime(active.bucket, undefined, false) : '最新'} · 纵轴单位 ms</span>
      </div>
      <div ref={ref} className="chart-frame">
        {width > 0 && (
          <svg width={width} height={HEIGHT} role="img" aria-label={`延迟曲线，${data.length} 个数据点，平均与 p95`}>
            {yTicks.map((v) => (
              <g key={v}>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} className="chart-grid" />
                <text x={PAD.left - 8} y={y(v)} className="chart-axis" textAnchor="end" dominantBaseline="middle">
                  {v >= 1000 ? `${(v / 1000).toFixed(v % 1000 ? 1 : 0)}s` : `${Math.round(v)}`}
                </text>
              </g>
            ))}
            {xTicks.map((t, i) => (
              <text key={t} x={x(t)} y={HEIGHT - 8} className="chart-axis" textAnchor={i === 0 ? 'start' : i === xTicks.length - 1 ? 'end' : 'middle'}>
                {xLabel(t)}
              </text>
            ))}
            {SERIES.map((s) => {
              const runs = segments(data.map((d) => ({ x: x(d.t), y: d[s.key as SeriesKey] === null ? null : y(d[s.key as SeriesKey] as number) })))
              return (
                <g key={s.key}>
                  {runs.map((run, i) =>
                    run.length === 1 ? (
                      <circle key={i} cx={run[0].x} cy={run[0].y} r={3} fill={s.color} />
                    ) : (
                      <polyline key={i} points={run.map((p) => `${p.x},${p.y}`).join(' ')} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                    ),
                  )}
                </g>
              )
            })}
            {active && (
              <g pointerEvents="none">
                <line x1={x(active.t)} x2={x(active.t)} y1={PAD.top} y2={PAD.top + plotH} className="chart-crosshair" />
                {SERIES.map((s) => {
                  const v = active[s.key as SeriesKey]
                  return v === null ? null : <circle key={s.key} cx={x(active.t)} cy={y(v)} r={4.5} fill={s.color} stroke="var(--bg-card)" strokeWidth={2} />
                })}
              </g>
            )}
            <rect x={PAD.left} y={PAD.top} width={plotW} height={plotH} fill="transparent" onPointerMove={onMove} onPointerLeave={() => setHover(null)} />
          </svg>
        )}
        {active && width > 0 && (
          <div className="chart-tooltip" style={{ left: x(active.t) > width / 2 ? Math.max(0, x(active.t) - TOOLTIP_W - 12) : Math.min(x(active.t) + 12, width - TOOLTIP_W), top: PAD.top }}>
            <div className="chart-tooltip-title">{formatDateTime(active.bucket, undefined, false)}</div>
            {SERIES.map((s) => (
              <div key={s.key} className="chart-tooltip-row">
                <i style={{ background: s.color }} />
                <span>{s.label}</span>
                <b className="tabular">{formatMs(active[s.key as SeriesKey])}</b>
              </div>
            ))}
            <div className="chart-tooltip-row muted">
              <span style={{ gridColumn: '2' }}>最小 / 最大</span>
              <b className="tabular">
                {formatMs(active.min)} / {formatMs(active.max)}
              </b>
            </div>
            <div className="chart-tooltip-row muted">
              <span style={{ gridColumn: '2' }}>样本数</span>
              <b className="tabular">{active.total}</b>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
