import { afterEach, describe, expect, it, vi } from 'vitest'
import legacyForecast from '../../../packages/contracts/examples/forecast.json'
import v3Forecast from '../../../packages/contracts/examples/forecast_kp_g1_v3.json'
import v4Forecast from '../../../packages/contracts/examples/forecast_kp_g1_v4.json'
import { getForecasts } from '../src/data/forecastsApi'

function request(...records: unknown[]) {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({
    generated_at_utc: '2026-12-08T12:05:00Z',
    forecasts: records,
  })))
  return getForecasts('/api/v1/forecasts', new AbortController().signal)
}

afterEach(() => vi.unstubAllGlobals())

const v4 = { ...v4Forecast, is_current: false }

describe('forecast API validation', () => {
  it('accepts mixed history and keeps other fields for an unsupported features version', async () => {
    const data = await request(
      { ...v4, feature_version: 'kp-features-v5', features: { newell_minutes: 42 } },
      v4, { ...v3Forecast, is_current: false }, { ...legacyForecast, is_current: false },
    )
    expect(data.forecasts).toMatchObject([
      { threshold: v4.threshold, feature_version: 'kp-features-v5', features: null },
      { feature_version: 'kp-features-v4', features: v4.features },
      { feature_version: 'kp-features-v3', features: v3Forecast.features },
      { feature_version: 'kp-features-v2', features: legacyForecast.features },
    ])
  })

  it('accepts nullable v4 features and zero probability', async () => {
    const record = { ...v4, probability_g1_plus: 0, above_threshold: false, features: { ...v4.features, newell_last60_mean: null } }
    expect((await request(record)).forecasts).toMatchObject([record])
  })

  it.each([
    { ...v4, features: { ...v4.features, newell_minutes: 181 } },
    { ...v4, features: { ...v4.features, pressure_minutes: 59.5 } },
    { ...v4, features: { ...v4.features, ey_p95_mv_m: undefined } },
    { ...v4, features: v3Forecast.features },
    { ...v4, status: 'insufficient_data', probability_g1_plus: 0, above_threshold: null },
    { ...v4, status: 'insufficient_data', probability_g1_plus: null, above_threshold: false },
  ])('reports an invalid response for malformed known records %#', async (record) => {
    await expect(request(record)).rejects.toMatchObject({ code: 'response' })
  })
})
