import { Chart } from '../components/Chart'
import { ForecastTable } from '../components/ForecastTable'
import { Icon, type IconName } from '../components/Icon'
import { Panel } from '../components/Panel'
import { Status } from '../components/Status'
import { Time } from '../components/Time'
import { metricKeys, metrics } from '../data/metrics'
import { blockMinutes, forecastStatus, inputCoverage, latestSample, receivedSamples, sampleStatus } from '../data/selectors'
import type { DashboardData, Metric } from '../data/types'
import { measurement, timeRange } from '../lib/format'

const metricIcons: Record<Metric, IconName> = { bz: 'bolt', speed: 'speed', density: 'density' }

function ProbabilityScale({ probability, alertThreshold }: { probability: number; alertThreshold: number }) {
  return (
    <div className="probability-scale" aria-label={`Prawdopodobieństwo ${probability}%. Próg alertu aplikacji ${alertThreshold}%.`}>
      <div className="scale-track" aria-hidden="true">
        <div className="scale-segments">
          {Array.from({ length: 20 }, (_, i) => <span className={i * 5 < probability ? 'filled' : undefined} key={i} />)}
        </div>
        <span className="scale-marker" style={{ left: `${alertThreshold}%` }} />
      </div>
      <div className="scale-labels" aria-hidden="true">
        <span>0%</span><span className="threshold-label" style={{ left: `${alertThreshold}%` }}>Próg {alertThreshold}%</span><span>100%</span>
      </div>
    </div>
  )
}

export function Overview({ forecasts, samples, now, interrupted, alertThreshold, modelVersion, source }: DashboardData) {
  const forecast = forecasts[0]
  const recent = receivedSamples(samples, now, now - blockMinutes)
  const latest = receivedSamples(samples, now)
  const coverage = inputCoverage(samples, forecast.start, 'bz')

  return (
    <div className="overview-grid">
      <Panel title="Prognoza aplikacji" icon="forecast" className="forecast-panel" action={<Status {...forecastStatus(forecast, alertThreshold)} />}>
        <div className="forecast-body">
          <div className="forecast-headline">
            <div>
              <p className="field-label">Prawdopodobieństwo G1+</p>
              <p className="forecast-value">{forecast.probability === null ? '—' : <>{forecast.probability}<span>%</span></>}</p>
            </div>
            <div className="forecast-period">
              <p className="field-label">Okres ważności</p>
              <p>{timeRange(forecast.start, forecast.start + blockMinutes)}</p>
            </div>
          </div>
          {forecast.probability === null
            ? <p className="forecast-unavailable"><Icon name="info" />{forecast.unavailableReason}</p>
            : <ProbabilityScale probability={forecast.probability} alertThreshold={alertThreshold} />}
          <dl className="forecast-meta">
            <div><dt>Wydano</dt><dd><Time minute={forecast.start} /></dd></div>
            <div><dt>Okno wejściowe</dt><dd>{timeRange(forecast.start - blockMinutes, forecast.start)}</dd></div>
            <div><dt>Model w scenariuszu</dt><dd>{modelVersion}</dd></div>
          </dl>
        </div>
      </Panel>

      <Panel title="Jakość danych" icon="signal" className="quality-panel" action={<Status text={interrupted ? 'Przerwa strumienia' : 'Strumień aktywny'} />}>
        <div className="quality-body">
          <dl className="quality-list">
            {(['bz', 'speed'] as const).map((metric) => {
              const sample = latestSample(latest, metric)
              return (
                <div className="quality-row" key={metric}>
                  <div><dt>{metric === 'bz' ? 'Pole magnetyczne' : 'Plazma'}</dt><dd>{sample ? <Time minute={sample.minute} /> : 'Brak pomiaru'}</dd></div>
                  <Status {...sampleStatus(sample, now)} />
                </div>
              )
            })}
          </dl>
          <div className="coverage">
            <div><label htmlFor="overview-coverage">Pokrycie Bz w oknie wejściowym</label><strong>{coverage}%</strong></div>
            <progress id="overview-coverage" value={coverage} max={100} />
          </div>
          <p className="source">Źródło <span>{source}</span></p>
        </div>
      </Panel>

      {metricKeys.map((metric) => {
        const sample = latestSample(latest, metric)
        const definition = metrics[metric]
        return (
          <Panel key={metric} title={definition.name} icon={metricIcons[metric]} className="metric-panel" action={<Status {...sampleStatus(sample, now)} />}>
            <div className="metric-body">
              <div><strong>{measurement(sample?.values[metric], metric)}</strong> <span>[{definition.unit}]</span></div>
              {sample && <Time minute={sample.minute} />}
            </div>
            <Chart samples={recent} metric={metric} start={now - blockMinutes} end={now} compact />
          </Panel>
        )
      })}

      <Panel title="Ostatnie prognozy" icon="history" className="recent-panel"
        action={<a className="text-link" href="#/historia">Otwórz historię<Icon name="arrow" /></a>}>
        <ForecastTable forecasts={forecasts.slice(0, 3)} alertThreshold={alertThreshold} />
      </Panel>
    </div>
  )
}
