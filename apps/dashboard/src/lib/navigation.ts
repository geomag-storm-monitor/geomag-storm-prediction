import type { ForecastEntry } from '../data/dashboardAdapter'

export function forecastHref(view: 'historia' | 'pomiary', block: ForecastEntry['forecast_time_utc']) {
  return `#/${view}?${new URLSearchParams({ blok: block })}`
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
