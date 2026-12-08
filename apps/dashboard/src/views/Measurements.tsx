import { useMemo, useState, type ReactNode } from 'react'
import { Chart } from '../components/Chart'
import { Panel } from '../components/Panel'
import { Time } from '../components/Time'
import type { DashboardSnapshot, ForecastEntry, MeasurementSeries } from '../data/dashboardAdapter'
import { metricIcons, metricKeys, metrics } from '../data/metrics'
import { blockMinutes, forecastInputs, metricValue, readingsInWindow } from '../data/selectors'
import { measurement, time, timeRange } from '../lib/format'

export function Measurements({ mag, plasma, now, latest, block, requestedBlock }: Pick<DashboardSnapshot, 'mag' | 'plasma' | 'now' | 'latest'> & {
  block?: ForecastEntry
  requestedBlock: boolean
}) {
  const [range, setRange] = useState(block ? 'block' : '180')
  const forecast = range === 'block' ? block : undefined
  const end = forecast?.start ?? now
  const start = forecast ? end - blockMinutes : now - Number(range)
  const series = useMemo(() => forecast
    ? { mag: forecastInputs(mag, forecast), plasma: forecastInputs(plasma, forecast) }
    : { mag: readingsInWindow(mag, start, end), plasma: readingsInWindow(plasma, start, end) },
  [mag, plasma, start, end, forecast])

  return (
    <MeasurementCharts window={{ ...series, start, end }} selectionKey={range} gapAfterMinutes={latest.staleAfterMinutes}
      showDate={Boolean(forecast)} notice={requestedBlock && !block && <p className="empty-state">Ten blok prognozy nie jest dostępny w wybranym scenariuszu.</p>}>
      <label className="select-field">Zakres
        <select value={range} onChange={(event) => setRange(event.target.value)}>
          {block && <option value="block">Okno wejściowe prognozy</option>}
          <option value="60">Ostatnia godzina</option>
          <option value="180">Ostatnie 3 godziny</option>
          <option value="360">Ostatnie 6 godzin</option>
        </select>
      </label>
    </MeasurementCharts>
  )
}

export function MeasurementCharts({ window, selectionKey, gapAfterMinutes, showDate, notice, children }: {
  window?: Pick<MeasurementSeries, 'mag' | 'plasma'> & { start: number; end: number }
  selectionKey: string
  gapAfterMinutes: number
  showDate: boolean
  notice?: ReactNode
  children: ReactNode
}) {
  const [selection, setSelection] = useState<{ key: string; id: string }>()
  const mag = window?.mag
  const plasma = window?.plasma
  const readings = useMemo(() => mag && plasma ? [...mag, ...plasma].sort((a, b) => a.minute - b.minute) : [], [mag, plasma])
  const selectedIndex = selection?.key === selectionKey ? readings.findIndex((sample) => sample.event_id === selection.id) : -1
  const activeIndex = selectedIndex < 0 ? readings.length - 1 : selectedIndex
  const selected = readings[activeIndex]
  const kindLabel = selected?.kind === 'mag' ? 'Pole magnetyczne' : 'Plazma'

  return (
    <div className="measurements-view">
      <Panel title="Zakres pomiarów" icon="clock" className="measurement-controls"
        action={window && <span className="muted">{timeRange(window.start, window.end, showDate)}</span>}>
        {notice}
        <div className="range-controls">
          {children}
          {selected && (
            <label className="sample-picker">Czas próbki <Time minute={selected.minute} seconds />
              <input aria-label="Wybierz próbkę" aria-valuetext={`${kindLabel}, ${time(selected.minute, true)} UTC`} type="range"
                min={0} max={readings.length - 1} value={activeIndex}
                onChange={(event) => setSelection({ key: selectionKey, id: readings[Number(event.target.value)].event_id })} />
            </label>
          )}
        </div>
        {selected ? (
          <dl className="sample-details">
            <div><dt>Rodzaj</dt><dd>{kindLabel}</dd></div>
            <div><dt>Źródło</dt><dd>{selected.source}</dd></div>
            <div><dt>Czas pomiaru</dt><dd><Time minute={selected.minute} withDate seconds /></dd></div>
            <div><dt>Czas odbioru</dt><dd><Time minute={selected.received} withDate seconds /></dd></div>
            {selected.quality !== 0 && selected.quality !== null && <div><dt>Jakość</dt><dd>Odrzucony pomiar ({selected.quality})</dd></div>}
            {selected.is_simulated && <div><dt>Symulacja</dt><dd>{selected.run_id}</dd></div>}
          </dl>
        ) : window && <p className="empty-state">Brak próbek w wybranym zakresie.</p>}
      </Panel>
      {window && metricKeys.map((metric) => {
        const kind = metric === 'bz' ? 'mag' : 'plasma'
        const active = selected?.kind === kind ? selected : undefined
        const value = metricValue(active, metric)
        return (
          <Panel key={metric} title={`${metrics[metric].name} [${metrics[metric].unit}]`} icon={metricIcons[metric]} className="chart-panel"
            action={active && <span className="value-tag">{value === null ? 'Brak wartości' : `${measurement(value, metric)} [${metrics[metric].unit}]`}</span>}>
            <Chart samples={window[kind]} metric={metric} start={window.start} end={window.end} gapAfterMinutes={gapAfterMinutes} selected={active} />
          </Panel>
        )
      })}
    </div>
  )
}
