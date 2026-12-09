import { MeasurementCards } from '../components/MeasurementCards'
import { ForecastTable } from '../components/ForecastTable'
import { Icon } from '../components/Icon'
import { Panel } from '../components/Panel'
import { Status } from '../components/Status'
import { Time } from '../components/Time'
import type { DashboardSnapshot, ForecastEntry } from '../data/dashboardAdapter'
import { blockMinutes, currentForecast, forecastStatus, readingsInWindow, readingStatus } from '../data/selectors'
import { percent, timeRange } from '../lib/format'
import { dashboardHref, forecastHref } from '../lib/navigation'

function ProbabilityScale({ probability, threshold }: { probability: number; threshold: number }) {
  return (
    <div className="probability-scale" aria-label={`Prawdopodobieństwo ${percent(probability)}. Próg modelu ${percent(threshold)}.`}>
      <div className="scale-track" aria-hidden="true">
        <div className="scale-segments">
          {Array.from({ length: 20 }, (_, i) => <span className={i / 20 < probability ? 'filled' : undefined} key={i} />)}
        </div>
        <span className="scale-marker" style={{ left: `${threshold * 100}%` }} />
      </div>
      <div className="scale-labels" aria-hidden="true">
        <span>0%</span><span>100%</span>
      </div>
    </div>
  )
}

export function CurrentForecastPanel({ forecast, api = false }: { forecast?: ForecastEntry; api?: boolean }) {
  return (
    <Panel title="Prognoza aplikacji" icon="forecast" className="forecast-panel"
      action={forecast && <Status {...forecastStatus(forecast)} />}>
      {forecast ? (
        <div className="forecast-body">
          <div className="forecast-headline">
            <div>
              <p className="field-label">Prawdopodobieństwo G1+</p>
              <p className="forecast-value">{forecast.status === 'forecast' ? percent(forecast.probability_g1_plus) : '—'}</p>
            </div>
            <div className="forecast-period">
              <p className="field-label">Okres ważności</p>
              <p>{timeRange(forecast.start, forecast.end, true)}</p>
            </div>
          </div>
          {forecast.status === 'forecast'
            ? <ProbabilityScale probability={forecast.probability_g1_plus} threshold={forecast.threshold} />
            : <p className="forecast-unavailable"><Icon name="info" />Niewystarczające dane do wyznaczenia prognozy w tym bloku.</p>}
          <dl className="forecast-meta">
            <div><dt>Wydano</dt><dd><Time minute={forecast.issued} withDate seconds /></dd></div>
            <div><dt>Okno wejściowe</dt><dd>{timeRange(forecast.start - blockMinutes, forecast.start)}</dd></div>
            <div><dt>Model</dt><dd>{forecast.model_version}</dd></div>
            <div><dt>Próg modelu</dt><dd>{percent(forecast.threshold)}</dd></div>
            <div><dt>Źródła</dt><dd>{forecast.sources.join(', ') || '—'}</dd></div>
            {forecast.is_simulated && <div><dt>Symulacja</dt><dd>{forecast.run_id}</dd></div>}
          </dl>
          {api && <a className="details-link" href={forecastHref('pomiary', forecast.forecast_time_utc, forecast.run_id)}>
            Zobacz pomiary w oknie wejściowym<Icon name="arrow" />
          </a>}
        </div>
      ) : <p className="empty-state">Brak bieżącej prognozy.</p>}
    </Panel>
  )
}

export function RecentForecasts({ forecasts, api = false, runId }: { forecasts: ForecastEntry[]; api?: boolean; runId?: string }) {
  return (
    <Panel title="Ostatnie prognozy" icon="history" className="recent-panel"
      action={<a className="text-link" href={dashboardHref('historia', runId)}>Otwórz historię<Icon name="arrow" /></a>}>
      <ForecastTable forecasts={forecasts.slice(0, 3)} includeRun={api} />
    </Panel>
  )
}

export function Overview({ forecasts, mag, plasma, now, latest, interrupted }: DashboardSnapshot & { interrupted: boolean }) {
  const forecast = currentForecast(forecasts)
  const start = now - blockMinutes
  const recent = { mag: readingsInWindow(mag, start, now), plasma: readingsInWindow(plasma, start, now) }

  return (
    <div className="overview-grid">
      <CurrentForecastPanel forecast={forecast} />
      <Panel title="Jakość danych" icon="signal" className="quality-panel"
        action={interrupted && <Status text="Przerwa strumienia demo" />}>
        <div className="quality-body">
          <dl className="quality-list">
            {(['mag', 'plasma'] as const).map((kind) => {
              const entry = latest[kind]
              return (
                <div className="quality-row" key={kind}>
                  <div><dt>{kind === 'mag' ? 'Pole magnetyczne' : 'Plazma'}</dt>
                    <dd>{entry.measurement ? <Time minute={entry.measurement.minute} seconds /> : '—'}</dd></div>
                  <Status {...readingStatus(entry)} />
                </div>
              )
            })}
          </dl>
          {forecast && (
            <div className="coverage">
              <div><label htmlFor="overview-coverage">Pokrycie Bz w oknie wejściowym</label><strong>{forecast.features.bz_minutes}/{blockMinutes} min</strong></div>
              <progress id="overview-coverage" value={forecast.features.bz_minutes} max={blockMinutes} />
            </div>
          )}
          <p className="source">Stan odczytów na <Time minute={latest.now} seconds /></p>
        </div>
      </Panel>

      <MeasurementCards latest={latest} series={{ ...recent, now }} />

      <RecentForecasts forecasts={forecasts} />
    </div>
  )
}
