import { metrics } from '../data/metrics'
import type { Metric } from '../data/types'

const minuteMs = 60_000
const clockOptions = { timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' } as const
const clock = new Intl.DateTimeFormat('pl-PL', clockOptions)
const preciseClock = new Intl.DateTimeFormat('pl-PL', { ...clockOptions, second: '2-digit' })
const calendar = new Intl.DateTimeFormat('pl-PL', { timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric' })
const percentage = new Intl.NumberFormat('pl-PL', { style: 'percent', maximumFractionDigits: 2 })

export function time(minute: number, seconds = false) {
  return (seconds ? preciseClock : clock).format(Math.round(minute * minuteMs))
}

export function date(minute: number) {
  return calendar.format(Math.round(minute * minuteMs))
}

export function dateTime(minute: number) {
  return new Date(Math.round(minute * minuteMs)).toISOString()
}

export function timeRange(start: number, end: number, withDate = false) {
  const withStartDate = withDate || date(start) !== date(end)
  const from = withStartDate ? `${date(start)}, ${time(start)}` : time(start)
  const to = date(start) !== date(end) ? `${date(end)}, ${time(end)}` : time(end)
  return `${from}–${to} UTC`
}

export function percent(value: number) {
  return percentage.format(value)
}

export function measurement(value: number | null | undefined, metric: Metric) {
  if (value == null) return '—'
  return value.toLocaleString('pl-PL', {
    minimumFractionDigits: metrics[metric].digits,
    maximumFractionDigits: metrics[metric].digits,
  })
}
