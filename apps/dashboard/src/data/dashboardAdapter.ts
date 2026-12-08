import type {
  ForecastRecord, ForecastsResponse, LatestMeasurementsResponse,
  Measurement, MeasurementsResponse,
} from './api-v1'

export type DashboardResponses = {
  measurements: MeasurementsResponse
  latest: LatestMeasurementsResponse
  forecasts: ForecastsResponse
}

export type Reading<T extends Measurement = Measurement> = T & { minute: number; received: number }

export type ForecastEntry = ForecastRecord & {
  start: number
  end: number
  issued: number
}

export function toMinute(utc: string) {
  return Date.parse(utc) / 60_000
}

function reading<T extends Measurement>(record: T): Reading<T> {
  return { ...record, minute: toMinute(record.measurement_time_utc), received: toMinute(record.received_at_utc) }
}

export function adaptDashboard({ measurements, latest, forecasts }: DashboardResponses) {
  return {
    now: toMinute(measurements.generated_at_utc),
    forecastNow: toMinute(forecasts.generated_at_utc),
    mag: measurements.mag.map(reading),
    plasma: measurements.plasma.map(reading),
    latest: {
      now: toMinute(latest.generated_at_utc),
      staleAfterMinutes: latest.stale_after_seconds / 60,
      mag: { ...latest.mag, measurement: latest.mag.measurement && reading(latest.mag.measurement) },
      plasma: { ...latest.plasma, measurement: latest.plasma.measurement && reading(latest.plasma.measurement) },
    },
    forecasts: forecasts.forecasts.map((record): ForecastEntry => ({
      ...record,
      start: toMinute(record.forecast_time_utc),
      end: toMinute(record.target_end_utc),
      issued: toMinute(record.issued_at_utc),
    })),
  }
}

export type DashboardSnapshot = ReturnType<typeof adaptDashboard>

