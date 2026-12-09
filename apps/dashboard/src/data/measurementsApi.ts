import type { LatestMeasurementsQuery, LatestMeasurementsResponse, MeasurementsQuery, MeasurementsResponse, UtcTimestamp } from './api-v1'
import { adaptLatestMeasurements, adaptMeasurements } from './dashboardAdapter'

const measurementsPath = '/api/v1/measurements'

export function latestMeasurementsUrl({ run_id }: LatestMeasurementsQuery) {
  const params = new URLSearchParams()
  if (run_id) params.set('run_id', run_id)
  return params.size ? `${measurementsPath}/latest?${params}` : `${measurementsPath}/latest`
}

export function measurementsUrl({ hours = 3, end_utc, run_id }: MeasurementsQuery) {
  const params = new URLSearchParams({ hours: String(hours) })
  if (end_utc) params.set('end_utc', end_utc)
  if (run_id) params.set('run_id', run_id)
  return `${measurementsPath}?${params}`
}

export function utcWindowEnd(value: string): UtcTimestamp | undefined {
  const formTime = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.0{1,3})?)?$/
  if (!formTime.test(value)) return undefined
  const normalized = value.split('.')[0]
  const utc = (normalized.length === 16 ? `${normalized}:00Z` : `${normalized}Z`) as UtcTimestamp
  const parsed = Date.parse(utc)
  if (!Number.isFinite(parsed)) return undefined
  if (new Date(parsed).toISOString().replace('.000Z', 'Z') === utc) return utc
}

export class ApiFailure extends Error {
  constructor(readonly code: number | 'response') {
    super(`Measurement API error: ${code}`)
  }
}

async function get<T, Result>(url: string, signal: AbortSignal, adapt: (payload: T) => Result) {
  const response = await fetch(url, { signal, cache: 'no-store' })
  if (!response.ok) throw new ApiFailure(response.status)
  try {
    return adapt(await response.json() as T)
  } catch {
    throw new ApiFailure('response')
  }
}

export function getMeasurements(url: string, signal: AbortSignal) {
  return get<MeasurementsResponse, ReturnType<typeof adaptMeasurements>>(url, signal, adaptMeasurements)
}

export function getLatestMeasurements(url: string, signal: AbortSignal) {
  return get<LatestMeasurementsResponse, ReturnType<typeof adaptLatestMeasurements>>(url, signal, adaptLatestMeasurements)
}
