import type { DashboardSnapshot, ForecastEntry, Reading } from './dashboardAdapter'
import type { Metric } from './types'

export const blockMinutes = 180
export const measurementStaleMinutes = 10

export function currentForecast(forecasts: ForecastEntry[]) {
  return forecasts.find((record) => record.is_current)
}

export function forecastStatus(forecast: ForecastEntry) {
  if (forecast.status === 'insufficient_data') return { text: 'Niewystarczające dane', tone: 'neutral' } as const
  if (forecast.above_threshold) return { text: 'Przekroczenie progu', tone: 'negative' } as const
  return { text: 'Poniżej progu', tone: 'positive' } as const
}

export function readingsInWindow<T extends Reading>(series: T[], start: number, end: number, receivedBy = Infinity) {
  return series.filter(({ minute, received }) => minute >= start && minute < end && received <= receivedBy)
}

export function forecastInputs<T extends Reading>(series: T[], forecast: ForecastEntry) {
  return readingsInWindow(series, forecast.start - blockMinutes, forecast.start, forecast.start)
}

export function metricValue(reading: Reading | undefined, metric: Metric) {
  if (!reading || (reading.quality !== 0 && reading.quality !== null)) return null
  if (reading.kind === 'mag') return metric === 'bz' ? reading.bz_gsm_nt : null
  if (metric === 'bz') return null
  return metric === 'speed' ? reading.speed_km_s : reading.density_cm3
}

export function readingStatus(latest: DashboardSnapshot['latest']['mag' | 'plasma'], pastFreshnessWindow = false) {
  if (!latest.measurement) return { text: 'Brak pomiaru', tone: 'neutral' } as const
  if (latest.is_stale || pastFreshnessWindow) return { text: 'Nieaktualne', tone: 'stale' } as const
  return { text: 'Świeże', tone: 'fresh' } as const
}
