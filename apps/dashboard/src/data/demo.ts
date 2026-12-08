import { sampleIntervalMinutes } from './selectors'
import type { Forecast, Sample } from './types'

const demoDay = Date.UTC(2026, 11, 8) / 60_000
export const initialMinute = demoDay + 725
export const finalMinute = demoDay + 755
export const recoveryMinute = demoDay + 741

export const demoMetadata = {
  alertThreshold: 60,
  modelVersion: 'kp-g1-v1',
  source: 'Lokalny scenariusz',
}

export const scenarios = {
  quiet: { name: 'Spokojne warunki', probability: 24 },
  threshold: { name: 'Przekroczenie progu', probability: 76 },
  'missing-bz': { name: 'Brak świeżego Bz', probability: null },
  interruption: { name: 'Przerwa i wznowienie strumienia', probability: null },
} as const

export type Scenario = keyof typeof scenarios

const forecastStarts = [720, 540, 360, 180]

export function getForecasts(scenario: Scenario): Forecast[] {
  const probability = scenarios[scenario].probability
  const probabilities = [probability, 18, 0, 13]
  return forecastStarts.map((start, index) => ({
    start: demoDay + start,
    probability: probabilities[index],
    unavailableReason: probabilities[index] === null ? 'Brak świeżego pomiaru Bz w oknie wejściowym.' : undefined,
  }))
}

export function getSamples(scenario: Scenario): Sample[] {
  return Array.from({ length: 76 }, (_, index) => {
    const offset = index * sampleIntervalMinutes
    const minute = demoDay + offset
    const storm = scenario === 'threshold' ? Math.min(1, Math.max(0, (index - 50) / 17)) : 0
    const interrupted = scenario === 'interruption' && offset >= 650 && offset < 740
    const bzMissing = interrupted || (scenario === 'missing-bz' && offset >= 650)
    const swing = Math.sin(index * 0.62) + 0.55 * Math.cos(index * 1.68)
    return {
      minute,
      received: minute + (index % 11 === 0 ? 5 : 1),
      values: {
        bz: bzMissing ? null : -2.6 + 2.5 * swing - 9 * storm,
        speed: interrupted ? null : 425 + 27 * swing + 160 * storm,
        density: interrupted ? null : 6.1 + 1.8 * swing + 4 * storm,
      },
    }
  })
}
