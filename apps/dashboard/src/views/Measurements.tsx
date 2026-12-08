import { useState } from 'react'
import { Chart } from '../components/Chart'
import type { IconName } from '../components/Icon'
import { Panel } from '../components/Panel'
import { Time } from '../components/Time'
import { metricKeys, metrics } from '../data/metrics'
import { blockMinutes, receivedSamples } from '../data/selectors'
import type { DashboardData, Metric } from '../data/types'
import { measurement, time, timeRange } from '../lib/format'

const metricIcons: Record<Metric, IconName> = { bz: 'bolt', speed: 'speed', density: 'density' }

export function Measurements({ samples, now, source, block }: Pick<DashboardData, 'samples' | 'now' | 'source'> & { block?: number }) {
  const [range, setRange] = useState(block === undefined ? '180' : 'block')
  const [selectedMinute, setSelectedMinute] = useState<number>()
  const isForecastWindow = range === 'block' && block !== undefined
  const end = isForecastWindow ? block : now
  const start = isForecastWindow ? block - blockMinutes : now - Number(range)
  const visible = receivedSamples(samples, end, start)
  const selectedIndex = visible.findIndex((sample) => sample.minute === selectedMinute)
  const activeIndex = selectedIndex < 0 ? visible.length - 1 : selectedIndex
  const selected = visible[activeIndex]

  return (
    <div className="measurements-view">
      <Panel title="Zakres pomiarów" icon="clock" className="measurement-controls"
        action={<span className="muted">{timeRange(start, end)}</span>}>
        <div className="range-controls">
          <label className="select-field"><span id="measurement-range-label">Zakres</span>
            <select aria-labelledby="measurement-range-label" value={range} onChange={(event) => { setRange(event.target.value); setSelectedMinute(undefined) }}>
              {block !== undefined && <option value="block">Okno wejściowe prognozy</option>}
              <option value="60">Ostatnia godzina</option>
              <option value="180">Ostatnie 3 godziny</option>
              <option value="360">Ostatnie 6 godzin</option>
            </select>
          </label>
          {selected && (
            <label className="sample-picker">Czas próbki <Time minute={selected.minute} />
              <input aria-label="Wybierz próbkę" aria-valuetext={`${time(selected.minute)} UTC`} type="range"
                min={0} max={visible.length - 1} value={activeIndex}
                onChange={(event) => setSelectedMinute(visible[Number(event.target.value)].minute)} />
            </label>
          )}
        </div>
        {selected ? (
          <dl className="sample-details">
            <div><dt>Źródło</dt><dd>{source}</dd></div>
            <div><dt>Czas pomiaru</dt><dd><Time minute={selected.minute} /></dd></div>
            <div><dt>Czas odbioru</dt><dd>{metricKeys.every((metric) => selected.values[metric] === null) ? 'Brak próbki' : <Time minute={selected.received} />}</dd></div>
          </dl>
        ) : <p className="empty-state">Brak próbek w wybranym zakresie.</p>}
      </Panel>
      {metricKeys.map((metric) => (
        <Panel key={metric} title={`${metrics[metric].name} [${metrics[metric].unit}]`} icon={metricIcons[metric]} className="chart-panel"
          action={<span className="value-tag">{selected?.values[metric] == null ? 'Brak pomiaru' : `${measurement(selected.values[metric], metric)} [${metrics[metric].unit}]`}</span>}>
          <Chart samples={visible} metric={metric} start={start} end={end} selected={selected} />
        </Panel>
      ))}
    </div>
  )
}
