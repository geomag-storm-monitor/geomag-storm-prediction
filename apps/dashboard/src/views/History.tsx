import { useState } from 'react'
import { ForecastTable } from '../components/ForecastTable'
import { Icon } from '../components/Icon'
import { Panel } from '../components/Panel'
import { Status } from '../components/Status'
import { Time } from '../components/Time'
import { blockMinutes, forecastStatus, inputCoverage } from '../data/selectors'
import type { DashboardData } from '../data/types'
import { timeRange } from '../lib/format'
import { forecastHref } from '../lib/navigation'

export function History({ forecasts, samples, now, alertThreshold, modelVersion, source, block }: DashboardData & { block?: number }) {
  const [status, setStatus] = useState('all')
  const [period, setPeriod] = useState('all')
  const [selected, setSelected] = useState(block)
  const filtered = forecasts.filter((forecast) =>
    (status === 'all' || forecastStatus(forecast, alertThreshold).tone === status) &&
    (period === 'all' || now - forecast.start <= Number(period)),
  )
  const forecast = filtered.find(({ start }) => start === selected) ?? filtered[0]

  return (
    <div className="history-grid">
      <Panel title="Prognozy aplikacji" icon="history" className="history-panel">
        <div className="history-filters">
          <label className="select-field"><span id="history-period-label">Okres</span>
            <select aria-labelledby="history-period-label" value={period} onChange={(event) => setPeriod(event.target.value)}>
            <option value="all">Wszystkie wpisy</option><option value="360">Ostatnie 6 godzin</option><option value="720">Ostatnie 12 godzin</option>
          </select></label>
          <label className="select-field"><span id="history-status-label">Stan</span>
            <select aria-labelledby="history-status-label" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="all">Wszystkie stany</option><option value="positive">Poniżej progu</option>
            <option value="negative">Przekroczenie progu</option><option value="neutral">Brak prognozy</option>
          </select></label>
        </div>
        <ForecastTable forecasts={filtered} alertThreshold={alertThreshold} selected={forecast?.start} onSelect={(entry) => setSelected(entry.start)} />
      </Panel>
      <Panel title="Szczegóły prognozy" icon="forecast" className="history-detail">
        {forecast ? (
          <>
            <div className="detail-status"><Status {...forecastStatus(forecast, alertThreshold)} /></div>
            <dl className="detail-list">
              <div><dt>Prawdopodobieństwo G1+</dt><dd>{forecast.probability === null ? '—' : `${forecast.probability}%`}</dd></div>
              <div><dt>Wydano</dt><dd><Time minute={forecast.start} /></dd></div>
              <div><dt>Okres ważności</dt><dd>{timeRange(forecast.start, forecast.start + blockMinutes)}</dd></div>
              <div><dt>Okno wejściowe</dt><dd>{timeRange(forecast.start - blockMinutes, forecast.start)}</dd></div>
              <div><dt>Pokrycie Bz</dt><dd>{inputCoverage(samples, forecast.start, 'bz')}%</dd></div>
              <div><dt>Próg alertu aplikacji</dt><dd>{alertThreshold}%</dd></div>
              <div><dt>Model w scenariuszu</dt><dd>{modelVersion}</dd></div>
              <div><dt>Źródło</dt><dd>{source}</dd></div>
            </dl>
            {forecast.unavailableReason && <p className="detail-reason"><Icon name="info" />{forecast.unavailableReason}</p>}
            <a className="details-link" href={forecastHref('pomiary', forecast.start)}>Zobacz pomiary z tego okresu<Icon name="arrow" /></a>
          </>
        ) : <p className="empty-state">Szczegóły pojawią się po wybraniu prognozy.</p>}
      </Panel>
    </div>
  )
}
