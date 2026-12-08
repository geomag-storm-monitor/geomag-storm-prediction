import { describe, expect, it } from 'vitest'
import { contractExamples } from '../src/data/contractExamples'
import { adaptDashboard } from '../src/data/dashboardAdapter'

describe('API v1 dashboard adapter', () => {
  const snapshot = adaptDashboard(contractExamples)

  it('keeps independently timed series and preserves measurement provenance', () => {
    expect(snapshot.mag.map((record) => record.measurement_time_utc.slice(11, 16))).toEqual(['11:58', '11:59', '12:00'])
    expect(snapshot.plasma.map((record) => record.measurement_time_utc.slice(11, 16))).toEqual(['11:49', '11:50'])
    expect(snapshot.mag[0].received - snapshot.mag[0].minute).toBe(5)
    expect(snapshot.mag[0]).toMatchObject({ source: 'SOLAR1', is_simulated: false, run_id: null })
  })

  it('preserves independent freshness and uses the latest response clock', () => {
    expect(snapshot.latest.mag.is_stale).toBe(false)
    expect(snapshot.latest.plasma.is_stale).toBe(true)
    expect(snapshot.latest.now - snapshot.latest.plasma.measurement!.minute).toBe(15)
    const absent = adaptDashboard({
      ...contractExamples,
      latest: { ...contractExamples.latest, mag: { measurement: null, is_stale: true } },
    })
    expect(absent.latest.mag.measurement).toBeNull()
    expect(absent.latest.plasma).toEqual(snapshot.latest.plasma)
  })

  it('keeps the forecast issue instant separate from its block boundaries', () => {
    const [current] = snapshot.forecasts

    expect(current).toMatchObject({ is_current: true, above_threshold: false, threshold: 0.081113 })
    expect(current.issued).toBeGreaterThan(current.start)
    expect(current.end - current.start).toBe(180)
    expect(current.issued_at_utc).toBe('2026-12-08T12:00:20Z')
  })
})

