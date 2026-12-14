import type { ForecastRecord, ForecastsQuery, ForecastsResponse } from './api-v1'
import { getApiResponse } from './apiClient'
import { adaptForecasts } from './dashboardAdapter'
import { blockMinutes } from './selectors'

export function forecastsUrl({ limit = 8, run_id }: ForecastsQuery) {
  const boundedLimit = Number.isFinite(limit) ? Math.min(100, Math.max(1, Math.trunc(limit))) : 8
  const params = new URLSearchParams({ limit: String(boundedLimit) })
  if (run_id) params.set('run_id', run_id)
  return `/api/v1/forecasts?${params}`
}

export function getForecasts(url: string, signal: AbortSignal) {
  return getApiResponse<ForecastsResponse, ReturnType<typeof adaptForecasts>>(url, signal, (response) => {
    const data = adaptForecasts({ ...response, forecasts: response.forecasts.map(readForecastFeatures) })
    if (!Number.isFinite(data.now) || data.forecasts.some((forecast) =>
      ![forecast.start, forecast.end, forecast.issued].every(Number.isFinite) || !isProbability(forecast.threshold)
      || forecast.schema_version !== 'forecast-v1'
      || !Array.isArray(forecast.sources) || !forecast.sources.every((source) => typeof source === 'string')
      || typeof forecast.is_current !== 'boolean' || !hasValidResult(forecast),
    )) throw new TypeError('Invalid forecast response')
    return data
  })
}

function isProbability(value: unknown): boolean {
  return typeof value === 'number' && value >= 0 && value <= 1
}

function hasValidResult(forecast: ForecastRecord) {
  switch (forecast.status) {
    case 'forecast':
      return isProbability(forecast.probability_g1_plus) && typeof forecast.above_threshold === 'boolean'
    case 'insufficient_data':
      return forecast.probability_g1_plus === null && forecast.above_threshold === null
    default:
      return false
  }
}

function isMinuteCount(value: unknown, limit = blockMinutes): boolean {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= limit
}

function isNullableNumber(value: unknown): boolean {
  return value === null || Number.isFinite(value)
}

function readForecastFeatures(record: ForecastRecord): ForecastRecord {
  const { feature_version: version, features } = record
  if (typeof version !== 'string' || version.length === 0) throw new TypeError('Invalid feature version')
  if (version !== 'kp-features-v2' && version !== 'kp-features-v3' && version !== 'kp-features-v4') {
    return { ...record, features: null }
  }

  if (!features || !isMinuteCount(features.bz_minutes)) throw new TypeError('Invalid forecast features')
  if (version === 'kp-features-v2') {
    if (![features.speed_minutes, features.density_minutes, features.bz_negative_minutes].every((count) => isMinuteCount(count))
      || !isMinuteCount(features.bz_recent_60_minutes, 60)
      || ![features.bz_gsm_mean_nt, features.speed_mean_km_s, features.density_mean_cm3,
        features.bz_min_nt, features.bz_recent_60_mean_nt].every(isNullableNumber)) {
      throw new TypeError('Invalid legacy forecast features')
    }
    return record
  }

  const plasmaFeatures = version === 'kp-features-v3'
    ? [features.pressure_max_npa, features.speed_max_km_s, features.ey_max_mv_m]
    : [features.pressure_p95_npa, features.speed_p95_km_s, features.ey_p95_mv_m]
  if (![features.plasma_minutes, features.newell_minutes, features.pressure_minutes].every((count) => isMinuteCount(count))
    || ![...plasmaFeatures, features.newell_mean, features.newell_last60_mean,
      features.ey_mean_mv_m, features.doy_cos, features.ut_cos].every(isNullableNumber)) {
    throw new TypeError('Invalid joint forecast features')
  }
  return record
}
