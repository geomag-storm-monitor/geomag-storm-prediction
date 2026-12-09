import { Chart } from './Chart'
import { Panel } from './Panel'
import { Status } from './Status'
import { Time } from './Time'
import type { LatestReadings, MeasurementSeries } from '../data/dashboardAdapter'
import { metricKeys, metrics, metricIcons } from '../data/metrics'
import { blockMinutes, measurementStaleMinutes, metricValue, readingStatus } from '../data/selectors'
import { measurement } from '../lib/format'

export function MeasurementCards({ latest, series, elapsedMinutes = 0 }: {
  latest?: LatestReadings
  series?: MeasurementSeries
  elapsedMinutes?: number
}) {
  return (
    <>
      {metricKeys.map((metric) => {
        const kind = metric === 'bz' ? 'mag' : 'plasma'
        const entry = latest?.[kind]
        const sample = entry?.measurement
        const age = sample && latest ? Math.max(0, latest.now - sample.minute + elapsedMinutes) : undefined
        const status = latest && age !== undefined && age > latest.staleAfterMinutes ? 'Nieaktualne' : entry && readingStatus(entry)
        const value = metricValue(sample ?? undefined, metric)
        const definition = metrics[metric]
        return (
          <Panel key={metric} title={definition.name} icon={metricIcons[metric]} className="metric-panel" action={status && <Status text={status} />}>
            {entry && <div className="metric-body">
              <div><strong>{measurement(value, metric)}</strong> <span>[{definition.unit}]</span></div>
              {sample && <Time minute={sample.minute} seconds />}
            </div>}
            {sample && age !== undefined && (
              <p className="metric-source muted">
                {sample.source} · Wiek odczytu {Math.floor(age)} min
                {sample.is_simulated && ` · Symulacja ${sample.run_id}`}{value === null && ' · Brak wartości'}
              </p>
            )}
            {series && <Chart samples={series[kind]} metric={metric} start={series.now - blockMinutes} end={series.now}
              gapAfterMinutes={latest?.staleAfterMinutes ?? measurementStaleMinutes} compact />}
          </Panel>
        )
      })}
    </>
  )
}
