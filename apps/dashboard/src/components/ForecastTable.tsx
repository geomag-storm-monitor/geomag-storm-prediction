import { blockMinutes, forecastStatus } from '../data/selectors'
import type { Forecast } from '../data/types'
import { time, timeRange } from '../lib/format'
import { forecastHref } from '../lib/navigation'
import { Status } from './Status'
import { Time } from './Time'

export function ForecastTable({ forecasts, alertThreshold, selected, onSelect }: {
  forecasts: Forecast[]
  alertThreshold: number
  selected?: number
  onSelect?: (forecast: Forecast) => void
}) {
  if (!forecasts.length) return <p className="empty-state">Brak prognoz spełniających wybrane kryteria.</p>

  return (
    <table className="forecast-table" aria-label="Prognozy aplikacji">
      <thead><tr><th scope="col">Okno prognozy (UTC)</th><th scope="col" className="issued-column">Wydano</th><th scope="col">G1+</th><th scope="col">Stan</th></tr></thead>
      <tbody>{forecasts.map((forecast) => (
        <tr key={forecast.start} className={forecast.start === selected ? 'selected-row' : undefined}>
          <th scope="row">
            {onSelect ? (
              <button type="button" className="row-button" aria-pressed={forecast.start === selected}
                aria-label={`Szczegóły prognozy ${timeRange(forecast.start, forecast.start + blockMinutes)}`}
                onClick={() => onSelect(forecast)}>
                {time(forecast.start)}–{time(forecast.start + blockMinutes)}
              </button>
            ) : <a className="table-link" href={forecastHref('historia', forecast.start)}>{time(forecast.start)}–{time(forecast.start + blockMinutes)}</a>}
          </th>
          <td className="issued-column"><Time minute={forecast.start} /></td>
          <td>{forecast.probability === null ? '—' : `${forecast.probability}%`}</td>
          <td><Status {...forecastStatus(forecast, alertThreshold)} /></td>
        </tr>
      ))}</tbody>
    </table>
  )
}
