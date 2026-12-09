import type { ForecastsQuery, ForecastsResponse } from './api-v1'
import { getApiResponse } from './apiClient'
import { adaptForecasts } from './dashboardAdapter'

export function forecastsUrl({ limit = 8, run_id }: ForecastsQuery) {
  const boundedLimit = Number.isFinite(limit) ? Math.min(100, Math.max(1, Math.trunc(limit))) : 8
  const params = new URLSearchParams({ limit: String(boundedLimit) })
  if (run_id) params.set('run_id', run_id)
  return `/api/v1/forecasts?${params}`
}

export function getForecasts(url: string, signal: AbortSignal) {
  return getApiResponse<ForecastsResponse, ReturnType<typeof adaptForecasts>>(url, signal, (response) => {
    const data = adaptForecasts(response)
    if (!Number.isFinite(data.now) || data.forecasts.some((forecast) =>
      ![forecast.start, forecast.end, forecast.issued, forecast.threshold, forecast.features?.bz_minutes].every(Number.isFinite)
      || !Array.isArray(forecast.sources) || typeof forecast.is_current !== 'boolean'
      || (forecast.status !== 'insufficient_data' && (forecast.status !== 'forecast'
        || !Number.isFinite(forecast.probability_g1_plus) || typeof forecast.above_threshold !== 'boolean')),
    )) throw new TypeError('Invalid forecast response')
    return data
  })
}
