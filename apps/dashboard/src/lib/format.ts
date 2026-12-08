import { metrics } from '../data/metrics'
import type { Metric } from '../data/types'

const minuteMs = 60_000

const clockFormat = new Intl.DateTimeFormat('pl-PL', {
  timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

export function time(minute: number) {
  return clockFormat.format(minute * minuteMs)
}

export function dateTime(minute: number) {
  return new Date(minute * minuteMs).toISOString()
}

export function timeRange(start: number, end: number) {
  return `${time(start)}–${time(end)} UTC`
}

export function measurement(value: number | null | undefined, metric: Metric) {
  if (value == null) return '—'
  return value.toLocaleString('pl-PL', {
    minimumFractionDigits: metrics[metric].digits,
    maximumFractionDigits: metrics[metric].digits,
  })
}
