import { describe, expect, it } from 'vitest'
import { contractExamples } from '../src/data/contractExamples'
import { adaptDashboard } from '../src/data/dashboardAdapter'
import { demoResponses, initialMinute, recoveryMinute } from '../src/data/demo'
import { currentForecast, forecastInputs, forecastStatus, metricValue, readingsInWindow, readingStatus } from '../src/data/selectors'

it.each(['quiet', 'threshold', 'missing-bz', 'missing-density', 'interruption'] as const)('uses contract provenance and event IDs in the %s scenario', (scenario) => {
  const { measurements, forecasts } = demoResponses(scenario, initialMinute)
  const runId = `dashboard-${scenario}`
  expect(measurements.mag.length).toBeGreaterThan(0)
  expect(measurements.plasma.length).toBeGreaterThan(0)
  expect(forecasts.forecasts.length).toBeGreaterThan(0)

  for (const record of [...measurements.mag, ...measurements.plasma]) {
    expect(record).toMatchObject({
      source: 'simulator', is_simulated: true, run_id: runId,
      event_id: `simulator:${record.kind}:${record.measurement_time_utc}:${runId}`,
    })
  }

  for (const forecast of forecasts.forecasts) {
    expect(forecast).toMatchObject({
      sources: ['simulator'], is_simulated: true, run_id: runId,
      model_version: 'kp-g1-v4', feature_version: 'kp-features-v4',
      event_id: `${forecast.model_version}:${forecast.forecast_time_utc}:${runId}`,
    })
  }
})

describe('forecast scenarios', () => {
  it.each([
    ['missing-bz', 59, 179],
    ['missing-density', 178, 59],
    ['interruption', 59, 59],
  ] as const)('keeps the input coverage for %s fixed as playback advances', (scenario, newell, pressure) => {
    for (const now of [initialMinute, recoveryMinute]) {
      expect(demoResponses(scenario, now).forecasts.forecasts[0]).toMatchObject({
        status: 'insufficient_data',
        features: { newell_minutes: newell, pressure_minutes: pressure },
      })
    }
  })

  it('distinguishes zero probability, insufficient data and an empty forecast list', () => {
    const { forecasts } = adaptDashboard(demoResponses('missing-bz', initialMinute))
    const [missing, zero] = forecasts

    expect(zero.probability_g1_plus).toBe(0)
    expect(forecastStatus(zero).text).toBe('Poniżej progu')
    expect(missing.probability_g1_plus).toBeNull()
    expect(forecastStatus(missing).text).toBe('Niewystarczające dane')
    expect(currentForecast(forecasts)).toBe(missing)
    expect(adaptDashboard(demoResponses('empty', initialMinute)).forecasts).toEqual([])
    expect(currentForecast([])).toBeUndefined()
  })

  it('takes the current flag and threshold decision from the record', () => {
    const [forecast] = adaptDashboard(demoResponses('threshold', initialMinute)).forecasts
    if (forecast.status !== 'forecast') throw new Error('Expected the threshold scenario to have a forecast')
    const past = { ...forecast, is_current: false }

    expect(currentForecast([past, forecast])).toBe(forecast)
    expect(currentForecast([past])).toBeUndefined()
    expect(forecastStatus(forecast).tone).toBe('negative')
    expect(forecastStatus({ ...forecast, above_threshold: false }).tone).toBe('positive')
  })
})

describe('measurement scenarios', () => {
  it('keeps stale Bz distinct from fresh plasma and from an absent reading', () => {
    const missing = adaptDashboard(demoResponses('missing-bz', initialMinute))
    const empty = adaptDashboard(demoResponses('empty', initialMinute))

    expect(readingStatus(missing.latest.mag)).toEqual({ text: 'Nieaktualne', tone: 'stale' })
    expect(readingStatus(missing.latest.plasma)).toEqual({ text: 'Świeże', tone: 'fresh' })
    expect(readingStatus(empty.latest.mag)).toEqual({ text: 'Brak pomiaru', tone: 'neutral' })
  })

  it('retains the last Bz timestamp during an interruption and updates at recovery', () => {
    const initial = adaptDashboard(demoResponses('interruption', initialMinute))
    const before = adaptDashboard(demoResponses('interruption', recoveryMinute - 1))
    const after = adaptDashboard(demoResponses('interruption', recoveryMinute))

    expect(before.latest.mag.measurement?.minute).toBe(initial.latest.mag.measurement?.minute)
    expect(readingStatus(before.latest.mag).tone).toBe('stale')
    expect(after.latest.mag.measurement?.minute).toBe(recoveryMinute - 1)
    expect(readingStatus(after.latest.mag).tone).toBe('fresh')
  })

  it('keeps late records in measurement history and applies both forecast window boundaries', () => {
    const snapshot = adaptDashboard(contractExamples)
    const [forecast] = snapshot.forecasts
    const start = forecast.start - 180
    const end = forecast.start
    const example = snapshot.mag[0]
    const opening = { ...example, minute: start, received: end }
    const tooEarly = { ...example, minute: start - 1, received: end }
    const late = { ...example, received: end + 1 / 6 }
    const atEnd = { ...example, minute: end, received: end }
    const series = [tooEarly, opening, late, atEnd]

    expect(late.received).toBeLessThan(forecast.issued)
    expect(readingsInWindow(series, start, end)).toEqual([opening, late])
    expect(forecastInputs(series, forecast)).toEqual([opening])
    expect(forecastInputs(snapshot.mag, forecast)).toEqual([])
    expect(forecastInputs(snapshot.plasma, forecast)).toEqual(snapshot.plasma)
  })

  it('masks invalid quality and keeps null values independent within a series', () => {
    const [plasma] = adaptDashboard(contractExamples).plasma
    const partial = { ...plasma, density_cm3: null }

    expect(metricValue(partial, 'speed')).toBe(plasma.speed_km_s)
    expect(metricValue(partial, 'density')).toBeNull()
    expect(metricValue({ ...plasma, quality: 1 }, 'speed')).toBeNull()
    expect(metricValue({ ...plasma, quality: null, speed_km_s: 0 }, 'speed')).toBe(0)
  })
})
