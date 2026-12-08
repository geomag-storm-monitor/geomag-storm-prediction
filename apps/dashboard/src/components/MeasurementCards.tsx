import { Chart } from './Chart'
import { Panel } from './Panel'
import { Status } from './Status'
import { Time } from './Time'
import type { LatestReadings, MeasurementSeries } from '../data/dashboardAdapter'
import { metricKeys, metrics, metricIcons } from '../data/metrics'
import { blockMinutes, measurementStaleMinutes, metricValue, readingStatus } from '../data/selectors'
import { measurement } from '../lib/format'

export function MeasurementCards({ latest, series }: { latest?: LatestReadings; series?: MeasurementSeries }) {
  return (
    <>
      {metricKeys.map((metric) => {
        const kind = metric === 'bz' ? 'mag' : 'plasma'
        const entry = latest?.[kind]
        const sample = entry?.measurement
        const value = metricValue(sample ?? undefined, metric)
        const definition = metrics[metric]
        return (
          <Panel key={metric} title={definition.name} icon={metricIcons[metric]} className="metric-panel" action={entry && <Status text={readingStatus(entry)} />}>
            {entry && <div className="metric-body">
              <div><strong>{measurement(value, metric)}</strong> <span>[{definition.unit}]</span></div>
              {sample && <Time minute={sample.minute} seconds />}
            </div>}
            {sample && latest && (
              <p className="metric-source muted">
                {sample.source} · Wiek odczytu {Math.max(0, Math.floor(latest.now - sample.minute))} min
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
