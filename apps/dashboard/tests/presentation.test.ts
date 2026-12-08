import { describe, expect, it } from 'vitest'
import { getForecasts } from '../src/data/demo'
import { blockMinutes } from '../src/data/selectors'
import { dateTime, measurement, timeRange } from '../src/lib/format'
import { forecastHref } from '../src/lib/navigation'

describe('forecast display', () => {
  const [forecast] = getForecasts('quiet')

  it('uses UTC for the forecast timestamp and measurement window', () => {
    expect(dateTime(forecast.start)).toBe('2026-12-08T12:00:00.000Z')
    expect(timeRange(forecast.start - blockMinutes, forecast.start)).toBe('09:00–12:00 UTC')
  })

  it('keeps stable deep links from overview to history and from history to measurements', () => {
    expect(forecastHref('historia', forecast.start)).toBe('#/historia?blok=720')
    expect(forecastHref('pomiary', forecast.start)).toBe('#/pomiary?blok=720')
  })

  it('formats a zero measurement as a value and a missing measurement as a dash', () => {
    expect(measurement(0, 'bz')).toBe('0,0')
    expect(measurement(null, 'bz')).toBe('—')
  })
})
