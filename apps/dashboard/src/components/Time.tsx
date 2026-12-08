import { date, dateTime, time } from '../lib/format'

export function Time({ minute, withDate = false, seconds = false }: { minute: number; withDate?: boolean; seconds?: boolean }) {
  return <time dateTime={dateTime(minute)}>{withDate && `${date(minute)}, `}{time(minute, seconds)} UTC</time>
}
