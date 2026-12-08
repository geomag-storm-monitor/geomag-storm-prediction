import { useId } from 'react'
import type { Reading } from '../data/dashboardAdapter'
import { metrics } from '../data/metrics'
import { metricValue } from '../data/selectors'
import type { Metric } from '../data/types'
import { time } from '../lib/format'

const width = 640
const height = 144

export function Chart({ samples, metric, start, end, gapAfterMinutes, selected, compact = false }: {
  samples: Reading[]
  metric: Metric
  start: number
  end: number
  gapAfterMinutes: number
  selected?: Reading
  compact?: boolean
}) {
  const patternId = useId()
  const x = (minute: number) => (minute - start) / (end - start) * width
  const values = samples.map((sample) => metricValue(sample, metric))
  const validValues = values.filter((value) => value !== null)
  const scale = metrics[metric].scale
  const min = Math.min(scale[0], ...validValues)
  const max = Math.max(scale[1], ...validValues)
  const y = (value: number) => height - (value - min) / (max - min) * height

  const points = samples.map(({ minute }, index) => ({ minute, value: values[index] }))
  const connects = (left: typeof points[number] | undefined, right: typeof points[number] | undefined) =>
    left?.value != null && right?.value != null && right.minute - left.minute <= gapAfterMinutes
  const path = points.map(({ minute, value }, i) => value === null
    ? ''
    : `${connects(points[i - 1], points[i]) ? 'L' : 'M'}${x(minute).toFixed(2)},${y(value).toFixed(2)}`).join(' ')
  const selectedValue = metricValue(selected, metric)

  return (
    <div className={compact ? 'chart chart--compact' : 'chart'}>
      {!compact && <div className="chart-y-axis" aria-hidden="true"><span>{max}</span><span>{(max + min) / 2}</span><span>{min}</span></div>}
      <div className="chart-plot">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <pattern id={patternId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
              <path d="M0 0v6" stroke="#777" strokeWidth="1" />
            </pattern>
          </defs>
          {[0, 0.25, 0.5, 0.75, 1].map((line) => <line key={line} className="chart-grid" x1={width * line} x2={width * line} y2={height} />)}
          {[0, 0.5, 1].map((line) => <line key={line} className="chart-grid" x2={width} y1={height * line} y2={height * line} />)}
          {points.map(({ minute, value }, i) => {
            const position = x(minute)
            const key = samples[i].event_id
            if (value === null) return <rect key={key} x={Math.max(0, position - 2)} width="4" height={height} fill={`url(#${patternId})`} />
            if (connects(points[i - 1], points[i]) || connects(points[i], points[i + 1])) return null
            return <circle key={key} cx={position} cy={y(value)} r="3" fill="white" />
          })}
          {metric === 'bz' && <line className="chart-zero" x2={width} y1={y(0)} y2={y(0)} />}
          <path className="chart-series" d={path} fill="none" />
          {selected && <line className="chart-marker" x1={x(selected.minute)} x2={x(selected.minute)} y2={height} />}
          {selected && selectedValue !== null && <circle cx={x(selected.minute)} cy={y(selectedValue)} r="3" fill="white" />}
        </svg>
        {!validValues.length && <span className="chart-empty">Brak pomiarów</span>}
      </div>
      {!compact && (
        <div className="chart-x-axis" aria-hidden="true">
          {[0, 0.25, 0.5, 0.75, 1].map((position) => <span key={position}>{time(start + (end - start) * position)}</span>)}
          <span className="chart-zone">UTC</span>
        </div>
      )}
    </div>
  )
}
