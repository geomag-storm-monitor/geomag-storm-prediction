import { describe, expect, it } from 'vitest'
import { contractExamples } from '../src/data/contractExamples'
import { adaptDashboard } from '../src/data/dashboardAdapter'
import { blockMinutes } from '../src/data/selectors'
import { dateTime, measurement, percent, timeRange } from '../src/lib/format'
import { forecastHref, resolveForecastBlock } from '../src/lib/navigation'

describe('forecast display', () => {
  const snapshot = adaptDashboard(contractExamples)
  const [forecast] = snapshot.forecasts

  it('uses UTC for the forecast timestamp and measurement window', () => {
    expect(dateTime(forecast.start)).toBe('2026-12-08T12:00:00.000Z')
    expect(dateTime(forecast.issued)).toBe('2026-12-08T12:00:20.000Z')
    expect(timeRange(forecast.start - blockMinutes, forecast.start)).toBe('09:00–12:00 UTC')
    expect(timeRange(forecast.start - 13 * 60, forecast.start)).toBe('07.12.2026, 23:00–08.12.2026, 12:00 UTC')
  })

  it('round-trips links for the same forecast time on different UTC dates', () => {
    const prior = {
      ...forecast, start: forecast.start - 1440,
      forecast_time_utc: '2026-12-07T12:00:00Z' as const,
    }
    const forecasts = [prior, forecast]
    const todayLink = forecastHref('pomiary', forecast.forecast_time_utc)
    const priorLink = forecastHref('pomiary', prior.forecast_time_utc)
    const blockFrom = (link: string) => new URLSearchParams(link.split('?')[1]).get('blok')

    expect(todayLink).not.toBe(priorLink)
    expect(resolveForecastBlock(forecasts, blockFrom(todayLink))).toBe(forecast)
    expect(resolveForecastBlock(forecasts, blockFrom(priorLink))).toBe(prior)
    expect(resolveForecastBlock(forecasts, '720')).toBeUndefined()
    expect(resolveForecastBlock(snapshot.forecasts, '720')).toBe(forecast)
  })

  it('formats proportions and distinguishes a zero measurement from a missing one', () => {
    expect(percent(0)).toMatch(/^0\s?%$/)
    expect(percent(0.081113)).toMatch(/^8,11\s?%$/)
    expect(measurement(0, 'bz')).toBe('0,0')
    expect(measurement(null, 'bz')).toBe('—')
  })
})
