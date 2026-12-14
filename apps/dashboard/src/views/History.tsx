import { useState } from 'react'
import { ForecastCoverage } from '../components/ForecastCoverage'
import { ForecastTable } from '../components/ForecastTable'
import { Icon } from '../components/Icon'
import { Panel } from '../components/Panel'
import { Status } from '../components/Status'
import { Time } from '../components/Time'
import type { DashboardSnapshot, ForecastEntry } from '../data/dashboardAdapter'
import { blockMinutes, forecastStatus } from '../data/selectors'
import { percent, timeRange } from '../lib/format'
import { forecastHref } from '../lib/navigation'

export function History({ forecasts, forecastNow, block, api = false }: Pick<DashboardSnapshot, 'forecasts' | 'forecastNow'> & {
  block?: ForecastEntry
  api?: boolean
}) {
  const [status, setStatus] = useState('all')
  const [period, setPeriod] = useState('all')
  const [selected, setSelected] = useState<string>()
  const filtered = forecasts.filter((forecast) =>
    (status === 'all' || forecastStatus(forecast).tone === status) &&
    (period === 'all' || forecastNow - forecast.start <= Number(period)),
  )
  const forecast = filtered.find(({ event_id }) => event_id === (selected ?? block?.event_id)) ?? filtered[0]

  return (
    <div className="history-grid">
      <Panel title="Prognozy aplikacji" icon="history" className="history-panel">
        <div className="history-filters">
          <label className="select-field">Okres
            <select value={period} onChange={(event) => setPeriod(event.target.value)}>
              <option value="all">Wszystkie wpisy</option><option value="360">Ostatnie 6 godzin</option><option value="720">Ostatnie 12 godzin</option>
            </select>
          </label>
          <label className="select-field">Stan
            <select name="forecast-status" value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="all">Wszystkie stany</option><option value="positive">Poniżej progu</option>
              <option value="negative">Przekroczenie progu</option><option value="neutral">Niewystarczające dane</option>
            </select>
          </label>
        </div>
        <ForecastTable forecasts={filtered} selected={forecast?.event_id} onSelect={(entry) => setSelected(entry.event_id)}
          emptyLabel={forecasts.length ? 'Brak prognoz spełniających wybrane kryteria.' : 'Brak prognoz.'} />
      </Panel>
      <Panel title="Szczegóły prognozy" icon="forecast" className="history-detail">
        {forecast ? (
          <>
            <div className="detail-status"><Status {...forecastStatus(forecast)} /></div>
            <dl className="detail-list">
              <div><dt>Prawdopodobieństwo G1+</dt><dd>{forecast.status === 'forecast' ? percent(forecast.probability_g1_plus) : '—'}</dd></div>
              <div><dt>Wydano</dt><dd><Time minute={forecast.issued} withDate seconds /></dd></div>
              <div><dt>Okres ważności</dt><dd>{timeRange(forecast.start, forecast.end, true)}</dd></div>
              <div><dt>Ważność</dt><dd>{forecast.is_current ? 'Bieżąca' : 'Zakończona'}</dd></div>
              <div><dt>Okno wejściowe</dt><dd>{timeRange(forecast.start - blockMinutes, forecast.start, true)}</dd></div>
              <div><dt>Próg modelu</dt><dd>{percent(forecast.threshold)}</dd></div>
              <div><dt>Model</dt><dd>{forecast.model_version}</dd></div>
              <div><dt>Źródła</dt><dd>{forecast.sources.join(', ') || '—'}</dd></div>
              {forecast.is_simulated && <div><dt>Symulacja</dt><dd>{forecast.run_id}</dd></div>}
            </dl>
            <ForecastCoverage forecast={forecast} />
            <a className="details-link" href={forecastHref('pomiary', forecast.forecast_time_utc, api ? forecast.run_id : undefined)}>
              {api ? 'Zobacz pomiary w oknie wejściowym' : 'Zobacz pomiary z tego okresu'}<Icon name="arrow" />
            </a>
          </>
        ) : <p className="empty-state">Brak prognozy do wyświetlenia.</p>}
      </Panel>
    </div>
  )
}
