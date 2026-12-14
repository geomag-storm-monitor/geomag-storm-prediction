import type { ForecastRecord, MagneticMeasurement, Measurement, PlasmaMeasurement, UtcTimestamp } from './api-v1'
import { contractExamples } from './contractExamples'
import { toMinute, type DashboardResponses } from './dashboardAdapter'

export const initialMinute = toMinute(contractExamples.measurements.generated_at_utc)
export const finalMinute = initialMinute + 30
export const recoveryMinute = initialMinute + 16
const staleAfterSeconds = contractExamples.latest.stale_after_seconds
const blockStart = toMinute(contractExamples.forecasts.forecasts[0].forecast_time_utc)
const simulatorSource = 'simulator'

export const scenarios = {
  quiet: { name: 'Przykładowe odpowiedzi API' },
  threshold: { name: 'Przekroczenie progu' },
  'missing-bz': { name: 'Brak świeżego Bz' },
  'missing-density': { name: 'Brak części pomiarów gęstości' },
  interruption: { name: 'Przerwa i wznowienie strumienia' },
  empty: { name: 'Brak danych' },
} as const

export type Scenario = keyof typeof scenarios

function timestamp(minute: number): UtcTimestamp {
  return new Date(Math.round(minute * 60_000)).toISOString().replace('.000Z', 'Z') as UtcTimestamp
}

function latestReading<T extends Measurement>(series: T[], now: number) {
  const measurement = series.at(-1)
  if (!measurement) return { measurement: null, is_stale: true } as const
  return { measurement, is_stale: (now - toMinute(measurement.measurement_time_utc)) * 60 > staleAfterSeconds }
}

function simulatedSeries(scenario: Scenario) {
  const mag: MagneticMeasurement[] = []
  const plasma: PlasmaMeasurement[] = []
  const run_id = `dashboard-${scenario}`
  const fields = { schema_version: 'measurement-v1', is_simulated: true, run_id, source: simulatorSource, quality: null } as const
  // Each stream has its own measurement and receipt times.
  for (let minute = blockStart - 12 * 60; minute < finalMinute; minute++) {
    if (scenario === 'interruption' && minute >= blockStart - 121 && minute < recoveryMinute - 1) continue
    const swing = Math.sin((minute - blockStart) / 8)
    const storm = scenario === 'threshold' ? Math.min(1, Math.max(0, (minute - blockStart + 180) / 150)) : 0
    if (scenario !== 'missing-bz' || minute < blockStart - 121) {
      const measurementTime = timestamp(minute)
      mag.push({
        ...fields, kind: 'mag', event_id: `${simulatorSource}:mag:${measurementTime}:${run_id}`,
        measurement_time_utc: measurementTime, received_at_utc: timestamp(minute + 1),
        bz_gsm_nt: -2.6 + 2.5 * swing - 9 * storm,
        by_gsm_nt: 1.8 * swing,
      })
    }
    const plasmaTime = timestamp(minute - 0.5)
    plasma.push({
      ...fields, kind: 'plasma', event_id: `${simulatorSource}:plasma:${plasmaTime}:${run_id}`,
      measurement_time_utc: plasmaTime, received_at_utc: timestamp(minute + 1.5),
      speed_km_s: 425 + 27 * swing + 160 * storm,
      density_cm3: scenario === 'missing-density' && minute > blockStart - 121 ? null : 6.1 + 1.8 * swing + 4 * storm,
    })
  }
  return { mag, plasma }
}

export function demoResponses(scenario: Scenario, now: number): DashboardResponses {
  const generated_at_utc = timestamp(now)
  const series = scenario === 'quiet' ? {
    mag: contractExamples.measurements.mag.map(labelQuietExample),
    plasma: contractExamples.measurements.plasma.map(labelQuietExample),
  }
    : scenario === 'empty' ? { mag: [], plasma: [] } : simulatedSeries(scenario)
  const mag = receivedBy(series.mag, now)
  const plasma = receivedBy(series.plasma, now)
  const forecasts = scenario === 'empty' ? [] : simulatedForecasts(scenario, now)

  return {
    measurements: { generated_at_utc, mag, plasma },
    latest: { generated_at_utc, stale_after_seconds: staleAfterSeconds, mag: latestReading(mag, now), plasma: latestReading(plasma, now) },
    forecasts: { generated_at_utc, forecasts },
  }
}

function labelQuietExample<T extends Measurement>(record: T): T {
  const run_id = 'dashboard-quiet'
  return {
    ...record, is_simulated: true, run_id, source: simulatorSource,
    event_id: `${simulatorSource}:${record.kind}:${record.measurement_time_utc}:${run_id}`,
  }
}

function receivedBy<T extends Measurement>(series: T[], now: number) {
  return series.filter((record) => toMinute(record.measurement_time_utc) < now && toMinute(record.received_at_utc) <= now)
}

function simulatedForecasts(scenario: Scenario, now: number): ForecastRecord[] {
  return contractExamples.forecasts.forecasts.map((record, index): ForecastRecord => {
    const run_id = `dashboard-${scenario}`
    const common = {
      ...record, run_id, is_simulated: true as const,
      event_id: `${record.model_version}:${record.forecast_time_utc}:${run_id}`,
      sources: [simulatorSource],
      is_current: now < toMinute(record.target_end_utc),
    }
    if (scenario === 'quiet') return common
    if (index === 0 && scenario !== 'threshold') {
      if (common.feature_version !== 'kp-features-v4' || !common.features) {
        throw new Error('Expected the current demo example to use kp-features-v4')
      }
      // Illustrative counts fixed at issuance, even as the demo clock advances.
      const noMag = scenario === 'missing-bz' || scenario === 'interruption'
      const noDensity = scenario === 'missing-density' || scenario === 'interruption'
      return {
        ...common,
        features: {
          ...common.features,
          bz_minutes: noMag ? 59 : 180,
          plasma_minutes: scenario === 'interruption' ? 59 : 179,
          newell_minutes: noMag ? 59 : 178,
          pressure_minutes: noDensity ? 59 : 179,
          newell_last60_mean: noMag ? null : common.features.newell_last60_mean,
        },
        status: 'insufficient_data', probability_g1_plus: null, above_threshold: null,
      }
    }
    if (index === 1) return { ...common, status: 'forecast', probability_g1_plus: 0, above_threshold: false }
    if (index === 0) return { ...common, status: 'forecast', probability_g1_plus: 0.76, above_threshold: true }
    return common
  })
}
