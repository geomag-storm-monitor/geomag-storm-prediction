const minutesPerDay = 24 * 60

// The existing demo links identify a block by its minute within the UTC day.
export function forecastBlockId(start: number) {
  return start % minutesPerDay
}

export function forecastHref(view: 'historia' | 'pomiary', start: number) {
  return `#/${view}?blok=${forecastBlockId(start)}`
}
