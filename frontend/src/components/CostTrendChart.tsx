import { useMemo, useState } from 'react'
import type { DailyMetric } from '../types'

interface CostTrendChartProps {
  data: DailyMetric[]
}

function shortDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value.slice(5, 10)
  return `${date.getMonth() + 1}/${date.getDate()}`
}

function scale(value: number, maximum: number, height: number): number {
  if (maximum <= 0) return 0
  return (value / maximum) * height
}

export function CostTrendChart({ data }: CostTrendChartProps) {
  const [focused, setFocused] = useState<number | null>(null)
  const points = useMemo(() => data.slice(-14), [data])
  const maxRuns = Math.max(1, ...points.map((item) => item.total_runs))
  const maxHours = Math.max(1, ...points.map((item) => item.estimated_hours_saved))
  const maxCost = Math.max(1, ...points.map((item) => item.total_cost_usd))
  const width = Math.max(520, points.length * 58 + 36)
  const chartHeight = 132
  const left = 30
  const baseY = chartHeight + 20
  const innerWidth = width - left - 18
  const step = points.length > 0 ? innerWidth / points.length : innerWidth
  const linePath = points.map((item, index) => {
    const x = left + step * index + step / 2
    const y = baseY - scale(item.estimated_hours_saved, maxHours, chartHeight)
    return `${index === 0 ? 'M' : 'L'} ${x} ${y}`
  }).join(' ')

  if (points.length === 0) {
    return (
      <section className="card" style={{ padding: 20 }} aria-label="运行趋势">
        <ChartHeader />
        <div className="surface-raised" style={{ minHeight: 220, borderRadius: 10, display: 'grid', placeItems: 'center', color: 'var(--text-muted)', fontSize: 13 }}>
          暂无运行数据
        </div>
      </section>
    )
  }

  return (
    <section className="card" style={{ padding: 20 }} aria-label="运行趋势">
      <ChartHeader />
      <div style={{ overflowX: 'auto' }}>
        <div style={{ minWidth: width }}>
          <div style={{ display: 'flex', gap: 16, alignItems: 'center', margin: '12px 0 8px', fontSize: 11, color: 'var(--text-secondary)' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><i style={{ width: 7, height: 7, background: 'var(--accent)', borderRadius: 2 }} />运行次数</span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><i style={{ width: 14, height: 2, background: 'var(--text-secondary)' }} />节省工时</span>
            <span className="muted" style={{ marginLeft: 'auto' }}>最近 14 天</span>
          </div>
          <svg className="tabular-nums" width={width} height={chartHeight + 55} role="img" aria-label="每日运行次数与节省工时趋势">
            <defs>
              <pattern id="trend-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line x1="0" y1="0" x2="0" y2="8" stroke="var(--accent)" strokeWidth="2" strokeOpacity="0.24" />
              </pattern>
            </defs>
            {[0, 0.5, 1].map((ratio) => {
              const y = baseY - chartHeight * ratio
              return <line key={ratio} x1={left} x2={width - 18} y1={y} y2={y} stroke="var(--line)" strokeWidth="1" />
            })}
            {points.map((item, index) => {
              const barWidth = Math.min(24, Math.max(12, step * 0.42))
              const x = left + step * index + (step - barWidth) / 2
              const barHeight = scale(item.total_runs, maxRuns, chartHeight)
              const y = baseY - barHeight
              return (
                <g key={item.date} onMouseEnter={() => setFocused(index)} onMouseLeave={() => setFocused(null)} tabIndex={0}>
                  <title>{`${shortDate(item.date)}，${item.total_runs} 次运行，${item.estimated_hours_saved.toFixed(1)} 小时节省`}</title>
                  <rect x={x - 8} y={0} width={barWidth + 16} height={baseY + 16} fill="transparent" />
                  <rect x={x} y={y} width={barWidth} height={barHeight} rx="4" fill="var(--accent)" opacity={focused === index ? 1 : 0.78} />
                  <rect x={x} y={y} width={barWidth} height={barHeight} rx="4" fill="url(#trend-hatch)" opacity={focused === index ? 0.85 : 0.55} />
                  <text className="tabular-nums" x={x + barWidth / 2} y={baseY + 30} textAnchor="middle" fill="var(--text-muted)" fontSize="10">{shortDate(item.date)}</text>
                  {focused === index ? <text className="tabular-nums" x={x + barWidth / 2} y={Math.max(13, y - 7)} textAnchor="middle" fill="var(--text)" fontSize="10">{item.total_runs}</text> : null}
                </g>
              )
            })}
            <path d={linePath} fill="none" stroke="var(--text-secondary)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            {points.map((item, index) => {
              const x = left + step * index + step / 2
              const y = baseY - scale(item.estimated_hours_saved, maxHours, chartHeight)
              return <circle key={`point-${item.date}`} cx={x} cy={y} r={focused === index ? 5 : 3.5} fill="var(--text-secondary)" stroke="var(--surface)" strokeWidth="2" onMouseEnter={() => setFocused(index)} />
            })}
          </svg>
        </div>
      </div>
      <div className="surface-raised" style={{ marginTop: 12, borderRadius: 10, padding: '10px 12px', display: 'flex', gap: 24, flexWrap: 'wrap' }}>
        <MetricSummary label="累计节省工时" value={`${points.reduce((sum, item) => sum + item.estimated_hours_saved, 0).toFixed(1)} h`} />
        <MetricSummary label="累计执行成本" value={`$${points.reduce((sum, item) => sum + item.total_cost_usd, 0).toFixed(2)}`} />
        <span className="muted" style={{ fontSize: 11, alignSelf: 'center' }}>成本数据采用独立指标展示，避免不同量纲共用坐标</span>
      </div>
      <table style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)', whiteSpace: 'nowrap' }} aria-label="每日趋势数据">
        <thead><tr><th>日期</th><th>运行次数</th><th>节省工时</th><th>执行成本</th></tr></thead>
        <tbody>{points.map((item) => <tr key={item.date}><td>{item.date}</td><td className="tabular-nums">{item.total_runs}</td><td className="tabular-nums">{item.estimated_hours_saved}</td><td className="tabular-nums">{item.total_cost_usd}</td></tr>)}</tbody>
      </table>
    </section>
  )
}

function ChartHeader() {
  return <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><div><h2 style={{ margin: 0, fontSize: 15, fontWeight: 650 }}>运行趋势</h2><p className="muted" style={{ margin: '4px 0 0', fontSize: 12 }}>运行量与节省工时的日变化</p></div></div>
}

function MetricSummary({ label, value }: { label: string; value: string }) {
  return <div><div className="muted" style={{ fontSize: 11 }}>{label}</div><div className="tabular-nums" style={{ marginTop: 2, fontSize: 15, fontWeight: 650 }}>{value}</div></div>
}
