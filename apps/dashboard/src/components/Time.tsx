import { dateTime, time } from '../lib/format'

export function Time({ minute }: { minute: number }) {
  return <time dateTime={dateTime(minute)}>{time(minute)} UTC</time>
}
