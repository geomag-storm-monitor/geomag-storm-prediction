import { describe, expect, it } from 'vitest'
import { demoMetadata, getForecasts, getSamples, initialMinute, recoveryMinute } from '../src/data/demo'
import { forecastStatus, inputCoverage, latestSample, receivedSamples, sampleStatus } from '../src/data/selectors'
import type { Sample } from '../src/data/types'

describe('forecast scenarios', () => {
  it('distinguishes a valid 0% result from an unavailable forecast', () => {
    const [, , zero] = getForecasts('quiet')
    const [missing] = getForecasts('missing-bz')

    expect(zero.probability).toBe(0)
    expect(forecastStatus(zero, demoMetadata.alertThreshold).text).toBe('Poniżej progu')
    expect(missing.probability).toBeNull()
    expect(missing.unavailableReason).toMatch(/Bz/)
    expect(forecastStatus(missing, demoMetadata.alertThreshold).text).toBe('Brak prognozy')
  })

  it('marks a forecast at the alert threshold as a threshold crossing', () => {
    const [forecast] = getForecasts('threshold')
    const threshold = demoMetadata.alertThreshold

    expect(forecastStatus(forecast, threshold).tone).toBe('negative')
    expect(forecastStatus({ ...forecast, probability: threshold }, threshold).tone).toBe('negative')
    expect(forecastStatus({ ...forecast, probability: threshold - 1 }, threshold).tone).toBe('positive')
  })
})

describe('synthetic measurements', () => {
  it('shows lower Bz coverage and stale Bz while plasma remains fresh', () => {
    const samples = getSamples('missing-bz')
    const [forecast] = getForecasts('missing-bz')
    const received = receivedSamples(samples, initialMinute)

    expect(inputCoverage(samples, forecast.start, 'bz')).toBe(61)
    expect(inputCoverage(samples, forecast.start, 'speed')).toBe(100)
    expect(sampleStatus(latestSample(received, 'bz'), initialMinute).text).toBe('Nieaktualne')
    expect(sampleStatus(latestSample(received, 'speed'), initialMinute).text).toBe('Świeże')
  })

  it('retains the last Bz timestamp during an interruption and updates at recovery', () => {
    const samples = getSamples('interruption')
    const initial = latestSample(receivedSamples(samples, initialMinute), 'bz')
    const beforeRecovery = latestSample(receivedSamples(samples, recoveryMinute - 1), 'bz')
    const afterRecovery = latestSample(receivedSamples(samples, recoveryMinute), 'bz')

    expect(initial?.minute).toBe(initialMinute - 85)
    expect(beforeRecovery?.minute).toBe(initial?.minute)
    expect(sampleStatus(beforeRecovery, recoveryMinute - 1).text).toBe('Nieaktualne')
    expect(afterRecovery?.minute).toBe(recoveryMinute - 1)
    expect(sampleStatus(afterRecovery, recoveryMinute).text).toBe('Świeże')
  })

  it('includes the start, excludes the end and ignores samples received after the cutoff', () => {
    const values = { bz: -1, speed: 420, density: 6 }
    const samples: Sample[] = [
      { minute: 9, received: 10, values },
      { minute: 10, received: 11, values },
      { minute: 18, received: 20, values },
      { minute: 19, received: 21, values },
      { minute: 20, received: 20, values },
    ]

    expect(receivedSamples(samples, 20, 10).map(({ minute }) => minute)).toEqual([10, 18])
  })

  it('distinguishes a late but recent measurement from a missing sample', () => {
    const sample: Sample = { minute: 10, received: 15, values: { bz: 0, speed: 420, density: 6 } }

    expect(latestSample([sample], 'bz')).toBe(sample)
    expect(sampleStatus(sample, 16).text).toBe('Opóźnione')
    expect(sampleStatus(undefined, 16).text).toBe('Brak danych')
  })
})
