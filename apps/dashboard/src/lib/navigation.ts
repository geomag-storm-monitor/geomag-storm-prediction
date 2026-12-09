import type { ForecastEntry } from '../data/dashboardAdapter'

export function dashboardHref(view: string, runId?: string | null, block?: string | null) {
  const query = new URLSearchParams()
  if (block) query.set('blok', block)
  if (runId) query.set('run_id', runId)
  return query.size ? `#/${view}?${query}` : `#/${view}`
}

export function forecastHref(view: 'historia' | 'pomiary', block: ForecastEntry['forecast_time_utc'], runId?: string | null) {
  return dashboardHref(view, runId, block)
}

export function resolveForecastBlock(forecasts: ForecastEntry[], block: string | null) {
  if (!block) return undefined

  // Older demo links used the number of minutes since UTC midnight.
  if (/^\d{1,4}$/.test(block)) {
    const matches = forecasts.filter(({ start }) => start % 1440 === Number(block))
    return matches.length === 1 ? matches[0] : undefined
  }

  return forecasts.find(({ forecast_time_utc }) => forecast_time_utc === block)
}
