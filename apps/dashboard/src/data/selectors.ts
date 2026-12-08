import type { Forecast, Metric, Sample } from './types'

export const blockMinutes = 180
export const sampleIntervalMinutes = 10

export function forecastStatus(forecast: Forecast, alertThreshold: number) {
  if (forecast.probability === null) return { text: 'Brak prognozy', tone: 'neutral' } as const
  if (forecast.probability >= alertThreshold) return { text: 'Przekroczenie progu', tone: 'negative' } as const
  return { text: 'Poniżej progu', tone: 'positive' } as const
}

export function receivedSamples(samples: Sample[], end: number, start = 0, limit = end) {
  return samples.filter((sample) => sample.minute >= start && sample.minute < end && sample.received <= limit)
}

export function latestSample(samples: Sample[], metric: Metric) {
  return samples.findLast((sample) => sample.values[metric] !== null)
}

export function sampleStatus(sample: Sample | undefined, now: number) {
  if (!sample) return { text: 'Brak danych', tone: 'neutral' } as const
  if (now - sample.minute > 20) return { text: 'Nieaktualne', tone: 'neutral' } as const
  if (sample.received - sample.minute > 3) return { text: 'Opóźnione', tone: 'neutral' } as const
  return { text: 'Świeże', tone: 'neutral' } as const
}

export function inputCoverage(samples: Sample[], start: number, metric: Metric) {
  const input = receivedSamples(samples, start, start - blockMinutes)
  return Math.round(input.filter((sample) => sample.values[metric] !== null).length / (blockMinutes / sampleIntervalMinutes) * 100)
}
