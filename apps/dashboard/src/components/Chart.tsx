import { useId } from 'react'
import { metrics } from '../data/metrics'
import { sampleIntervalMinutes } from '../data/selectors'
import type { Metric, Sample } from '../data/types'
import { time } from '../lib/format'

const width = 640
const height = 144

export function Chart({ samples, metric, start, end, selected, compact = false }: {
  samples: Sample[]
  metric: Metric
  start: number
  end: number
  selected?: Sample
  compact?: boolean
}) {
  const [min, max] = metrics[metric].scale
  const patternId = useId()
  const x = (minute: number) => (minute - start) / (end - start) * width
  const y = (value: number) => height - (value - min) / (max - min) * height
  const gaps: number[] = []
  let path = ''
  let previous: number | undefined
  for (const { minute, values } of samples) {
    const value = values[metric]
    if (value === null) {
      gaps.push(minute)
      previous = undefined
      continue
    }
    path += `${previous === minute - sampleIntervalMinutes ? 'L' : 'M'}${x(minute).toFixed(2)},${y(value).toFixed(2)} `
    previous = minute
  }
  const selectedValue = selected?.values[metric]
  const hasData = Boolean(path)

  return (
    <div className={compact ? 'chart chart--compact' : 'chart'}>
      {!compact && <div className="chart-y-axis" aria-hidden="true"><span>{max}</span><span>{(max + min) / 2}</span><span>{min}</span></div>}
      <div className="chart-plot">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <pattern id={patternId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
              <path d="M0 0v6" stroke="#404040" strokeWidth="1" />
            </pattern>
          </defs>
          {[0, 0.25, 0.5, 0.75, 1].map((line) => <line key={line} className="chart-grid" x1={width * line} x2={width * line} y2={height} />)}
          {[0, 0.5, 1].map((line) => <line key={line} className="chart-grid" x2={width} y1={height * line} y2={height * line} />)}
          {gaps.map((minute) => <rect key={minute} x={x(minute)} width={Math.min(x(minute + sampleIntervalMinutes), width) - x(minute)} height={height} fill={`url(#${patternId})`} />)}
          {metric === 'bz' && <line className="chart-zero" x2={width} y1={y(0)} y2={y(0)} />}
          <path className="chart-series" d={path} fill="none" />
          {selected && <line className="chart-marker" x1={x(selected.minute)} x2={x(selected.minute)} y2={height} />}
          {selected && selectedValue != null && <circle cx={x(selected.minute)} cy={y(selectedValue)} r="3" fill="white" />}
        </svg>
        {!hasData && <span className="chart-empty">Brak pomiarów</span>}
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
