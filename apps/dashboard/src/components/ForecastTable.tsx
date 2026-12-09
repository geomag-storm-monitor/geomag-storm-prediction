import type { ForecastEntry } from '../data/dashboardAdapter'
import { forecastStatus } from '../data/selectors'
import { date, percent, time, timeRange } from '../lib/format'
import { forecastHref } from '../lib/navigation'
import { Status } from './Status'
import { Time } from './Time'

export function ForecastTable({ forecasts, selected, onSelect, includeRun = false, emptyLabel = 'Brak prognoz.' }: {
  forecasts: ForecastEntry[]
  selected?: string
  onSelect?: (forecast: ForecastEntry) => void
  includeRun?: boolean
  emptyLabel?: string
}) {
  if (!forecasts.length) return <p className="empty-state">{emptyLabel}</p>

  return (
    <table className="forecast-table" aria-label="Prognozy aplikacji">
      <thead><tr><th scope="col">Okno prognozy (UTC)</th><th scope="col" className="issued-column">Wydano</th><th scope="col">G1+</th><th scope="col">Stan</th></tr></thead>
      <tbody>{forecasts.map((forecast) => {
        const isSelected = forecast.event_id === selected
        const validity = <><span className="muted forecast-date">{date(forecast.start)}</span>{time(forecast.start)}–{time(forecast.end)}</>
        return (
          <tr key={forecast.event_id} className={isSelected ? 'selected-row' : undefined}>
            <th scope="row">
              {onSelect ? (
                <button type="button" className="row-button" aria-pressed={isSelected}
                  aria-label={`Szczegóły prognozy ${timeRange(forecast.start, forecast.end, true)}`}
                  onClick={() => onSelect(forecast)}>{validity}</button>
              ) : <a className="table-link" href={forecastHref('historia', forecast.forecast_time_utc, includeRun ? forecast.run_id : undefined)}>{validity}</a>}
            </th>
            <td className="issued-column"><Time minute={forecast.issued} seconds /></td>
            <td>{forecast.status === 'forecast' ? percent(forecast.probability_g1_plus) : '—'}</td>
            <td><Status {...forecastStatus(forecast)} />{forecast.is_simulated && <span className="muted forecast-date">Symulacja</span>}</td>
          </tr>
        )
      })}</tbody>
    </table>
  )
}
