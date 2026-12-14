// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../src/app/App'
import { contractExamples } from '../src/data/contractExamples'
import { forecastsUrl } from '../src/data/forecastsApi'
import { latestMeasurementsUrl, measurementsUrl, utcWindowEnd } from '../src/data/measurementsApi'

const seriesResponse = () => Response.json(contractExamples.measurements)
const latestResponse = () => Response.json(contractExamples.latest)
const forecastResponse = () => Response.json(contractExamples.forecasts)
const exampleApi = (url: string) => url.includes('/forecasts') ? forecastResponse()
  : url.includes('/latest') ? latestResponse() : seriesResponse()

describe('measurement query parameters', () => {
  it('omits the rolling end and encodes a known simulation run for both paths', () => {
    expect(measurementsUrl({})).toBe('/api/v1/measurements?hours=3')
    expect(latestMeasurementsUrl({})).toBe('/api/v1/measurements/latest')
    const fixed = utcWindowEnd('2026-12-08T12:05')
    const chart = new URLSearchParams(measurementsUrl({ hours: 24, end_utc: fixed, run_id: 'storm+1' }).split('?')[1])
    const latest = new URLSearchParams(latestMeasurementsUrl({ run_id: 'storm+1' }).split('?')[1])
    expect(chart.get('end_utc')).toBe('2026-12-08T12:05:00Z')
    expect(chart.get('hours')).toBe('24')
    expect(latest.get('run_id')).toBe(chart.get('run_id'))
    expect(latest.get('run_id')).toBe('storm+1')
    expect(utcWindowEnd('2026-02-31T12:05')).toBeUndefined()
  })
})

describe('forecast query parameters', () => {
  it('uses the default, bounds the limit and encodes a known run', () => {
    expect(forecastsUrl({})).toBe('/api/v1/forecasts?limit=8')
    expect(forecastsUrl({ limit: 105, run_id: 'storm+1' })).toBe('/api/v1/forecasts?limit=100&run_id=storm%2B1')
    expect(forecastsUrl({ limit: 0 })).toBe('/api/v1/forecasts?limit=1')
    expect(forecastsUrl({ limit: 4.5 })).toBe('/api/v1/forecasts?limit=4')
  })
})

describe('dashboard API mode', () => {
  let host: HTMLDivElement
  let root: Root

  beforeEach(() => {
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    window.history.replaceState(null, '', '#/przeglad')
    host = document.createElement('div')
    document.body.append(host)
    root = createRoot(host)
  })

  afterEach(async () => {
    await act(() => root.unmount())
    host.remove()
    vi.useRealTimers()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  function select(name: string, value: string) {
    return act(() => {
      const field = host.querySelector<HTMLSelectElement>(`select[name="${name}"]`)!
      field.value = value
      field.dispatchEvent(new Event('change', { bubbles: true }))
    })
  }

  function navigate(hash: string) {
    return act(() => {
      window.history.replaceState(null, '', hash)
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    })
  }

  const goToMeasurements = () => navigate('#/pomiary')

  function apply(name: string, value: string) {
    return act(() => {
      const field = host.querySelector<HTMLInputElement>(`input[name="${name}"]`)!
      field.value = value
      field.form!.requestSubmit()
    })
  }

  it('shows the advancing UTC clock in API mode and the scenario clock in Demo', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-09T08:13:59Z') })
    vi.stubGlobal('fetch', vi.fn(async (url: string) => exampleApi(url)))
    await act(() => root.render(<App />))
    const clock = () => host.querySelector('.topbar-clock time')?.textContent
    expect(clock()).toBe('12:05 UTC')

    await select('mode', 'api')
    expect(clock()).toBe('08:13 UTC')
    await act(() => vi.advanceTimersByTimeAsync(1_000))
    expect(clock()).toBe('08:14 UTC')

    await select('mode', 'demo')
    expect(clock()).toBe('12:05 UTC')
  })

  it('leaves demo offline, uses independent latest states and does not fetch for slider input', async () => {
    const fetcher = vi.fn(async (url: string) => exampleApi(url))
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    expect(host.textContent).toContain('Dane demo')
    expect(fetcher).not.toHaveBeenCalled()

    await select('mode', 'api')
    expect(fetcher.mock.calls.map(([url]) => url).sort()).toEqual([
      '/api/v1/forecasts?limit=8', '/api/v1/measurements/latest', '/api/v1/measurements?hours=3',
    ])
    expect(host.textContent).toContain('Świeże')
    expect(host.textContent).toContain('Nieaktualne')
    expect(host.querySelector('.forecast-panel')?.textContent).toContain('kp-g1-v4')
    expect(host.querySelector('.forecast-panel')?.textContent).toContain('Bz + By + prędkość174/180 min')
    expect(host.textContent).not.toContain('Dane demo')

    await goToMeasurements()
    const before = fetcher.mock.calls.length
    const slider = host.querySelector<HTMLInputElement>('input[type=range]')!
    const latestLabel = slider.getAttribute('aria-valuetext')
    await act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(slider, '0')
      slider.dispatchEvent(new Event('input', { bubbles: true }))
    })
    expect(slider.getAttribute('aria-valuetext')).not.toBe(latestLabel)
    expect(fetcher).toHaveBeenCalledTimes(before)
  })

  it('drops a late reply when the range changes and aborts when leaving API mode', async () => {
    const pending: Array<{ signal?: AbortSignal | null; resolve: (response: Response) => void }> = []
    const fetcher = vi.fn((_url: string, options?: RequestInit) => new Promise<Response>((resolve) => {
      pending.push({ resolve, signal: options?.signal })
    }))
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await goToMeasurements()
    await select('mode', 'api')
    expect(host.textContent).toContain('Pobieranie danych')

    await select('hours', '6')
    expect(pending[0].signal?.aborted).toBe(true)
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      '/api/v1/measurements?hours=3', '/api/v1/measurements?hours=6',
    ])
    await act(() => pending[1].resolve(Response.json({ ...contractExamples.measurements, mag: [], plasma: [] })))
    await act(() => pending[0].resolve(seriesResponse()))
    expect(host.textContent).toContain('Brak próbek w wybranym zakresie.')
    expect(host.querySelector('input[type=range]')).toBeNull()

    await select('hours', '1')
    await select('mode', 'demo')
    expect(pending[2].signal?.aborted).toBe(true)
    await act(() => pending[2].resolve(seriesResponse()))
    expect(host.textContent).toContain('Dane demo')
    expect(host.textContent).not.toContain('Połączono z API')
  })

  it('waits for a run ID, uses it for all three endpoints and stops polling a fixed UTC window', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async (url: string) => Response.json(url.includes('/forecasts')
      ? { ...contractExamples.forecasts, forecasts: [] }
      : url.includes('/latest')
        ? { ...contractExamples.latest, mag: { measurement: null, is_stale: true }, plasma: { measurement: null, is_stale: true } }
        : { ...contractExamples.measurements, mag: [], plasma: [] }))
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await select('mode', 'simulation')
    expect(fetcher).not.toHaveBeenCalled()
    await apply('run_id', ' storm+1 ')
    expect(fetcher.mock.calls.slice(-3).map(([url]) => url).sort()).toEqual([
      '/api/v1/forecasts?limit=8&run_id=storm%2B1',
      '/api/v1/measurements/latest?run_id=storm%2B1', '/api/v1/measurements?hours=3&run_id=storm%2B1',
    ])
    expect(host.textContent).toContain('Dane symulowane · storm+1')
    const link = host.querySelector<HTMLAnchorElement>('.navigation a[href^="#/pomiary"]')!
    expect(link.hash).toBe('#/pomiary?run_id=storm%2B1')
    expect(host.querySelector<HTMLAnchorElement>('.recent-panel .text-link')?.hash).toBe('#/historia?run_id=storm%2B1')
    await navigate(link.hash)
    expect(host.querySelector<HTMLInputElement>('input[name="run_id"]')?.value).toBe('storm+1')

    await apply('end_utc', '2026-12-08T12:05')
    expect(fetcher.mock.lastCall?.[0]).toBe('/api/v1/measurements?hours=3&end_utc=2026-12-08T12%3A05%3A00Z&run_id=storm%2B1')
    const fixedCalls = fetcher.mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(fetcher).toHaveBeenCalledTimes(fixedCalls)

    await apply('end_utc', '')
    expect(fetcher.mock.lastCall?.[0]).toBe('/api/v1/measurements?hours=3&run_id=storm%2B1')
  })

  it('keeps the previous response during a 503, retries and displays recovery', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn()
      .mockImplementationOnce(async () => seriesResponse())
      .mockImplementationOnce(async () => new Response(null, { status: 503 }))
      .mockImplementationOnce(async () => seriesResponse())
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await goToMeasurements()
    await select('mode', 'api')
    expect(host.querySelector('input[type=range]')).not.toBeNull()

    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(host.textContent).toContain('Magazyn pomiarów jest niedostępny (503).')
    expect(host.textContent).toContain('Dane z ostatniej udanej odpowiedzi')
    expect(host.querySelector('input[type=range]')).not.toBeNull()

    await act(() => host.querySelector<HTMLButtonElement>('.api-notice button')!.click())
    expect(fetcher).toHaveBeenCalledTimes(3)
    expect(host.textContent).not.toContain('503')
    expect(host.textContent).toContain('Połączono z API.')
  })

  it('updates the age and freshness of retained readings while the API is unavailable', async () => {
    vi.useFakeTimers()
    let available = true
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (!available) return new Response(null, { status: 503 })
      return url.endsWith('/latest') ? latestResponse() : seriesResponse()
    }))
    await act(() => root.render(<App />))
    await select('mode', 'api')
    expect(host.textContent).toContain('Wiek odczytu 5 min')
    expect(host.textContent).toContain('Świeże')

    available = false
    await act(() => vi.advanceTimersByTimeAsync(6 * 60_000))
    expect(host.textContent).toContain('Dane z ostatniej udanej odpowiedzi')
    expect(host.textContent).toContain('Wiek odczytu 11 min')
    expect(host.textContent).not.toContain('Świeże')
  })

  it('restores the applied UTC window after leaving Measurements', async () => {
    const fetcher = vi.fn(async (url: string) => url.endsWith('/latest') ? latestResponse() : seriesResponse())
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await select('mode', 'api')
    await goToMeasurements()
    await select('hours', '6')
    await apply('end_utc', '2026-12-08T12:05:01')
    const url = fetcher.mock.lastCall?.[0]
    expect(url).toBe('/api/v1/measurements?hours=6&end_utc=2026-12-08T12%3A05%3A01Z')
    await act(() => {
      window.history.replaceState(null, '', '#/przeglad')
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    })
    await goToMeasurements()

    expect(host.querySelector<HTMLSelectElement>('select[name="hours"]')?.value).toBe('6')
    const restoredEnd = host.querySelector<HTMLInputElement>('input[name="end_utc"]')!.value
    expect(utcWindowEnd(restoredEnd)).toBe('2026-12-08T12:05:01Z')
    expect(fetcher.mock.lastCall?.[0]).toBe(url)
  })

  it('aborts a timed out request and can retry immediately', async () => {
    vi.useFakeTimers()
    let signal: AbortSignal | null | undefined
    const fetcher = vi.fn()
      .mockImplementationOnce((_url: string, options: RequestInit) => {
        signal = options.signal
        return new Promise<Response>(() => {})
      })
      .mockResolvedValueOnce(seriesResponse())
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await goToMeasurements()
    await select('mode', 'api')
    await act(() => vi.advanceTimersByTimeAsync(10_000))

    expect(signal?.aborted).toBe(true)
    expect(host.textContent).toContain('API nie odpowiedziało w ciągu 10 sekund.')
    await act(() => host.querySelector<HTMLButtonElement>('.api-notice button')!.click())
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(host.textContent).toContain('Połączono z API.')
  })

  it.each([422, 502])('shows an initial HTTP %s error without suggesting an empty result', async (status) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status })))
    await act(() => root.render(<App />))
    await goToMeasurements()
    await select('mode', 'api')
    expect(host.textContent).toContain(status === 422 ? 'API odrzuciło parametry zapytania (422).' : 'Brak połączenia z API.')
    expect(host.textContent).not.toContain('Brak próbek')
  })

  it('keeps API block order, opens history details from Overview and applies a status filter', async () => {
    const fetcher = vi.fn(async (url: string) => exampleApi(url))
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await select('mode', 'api')
    const links = [...host.querySelectorAll<HTMLAnchorElement>('.forecast-table .table-link')]
    expect(links.map((link) => new URLSearchParams(link.hash.split('?')[1]).get('blok')))
      .toEqual(contractExamples.forecasts.forecasts.map((forecast) => forecast.forecast_time_utc))
    await navigate(links[1].hash)
    expect(host.querySelector('.history-detail')?.textContent).toContain('41%')
    expect(host.querySelector('.history-detail')?.textContent).toContain('09:00:20 UTC')
    expect(host.querySelector('.history-detail')?.textContent).toContain('Zakończona')
    expect(fetcher.mock.calls.filter(([url]) => url.includes('/forecasts'))).toHaveLength(1)

    await select('forecast-status', 'neutral')
    expect(host.querySelectorAll('.forecast-table tbody tr')).toHaveLength(1)
    expect(host.querySelector('.history-detail')?.textContent).toContain('Niewystarczające dane')
    expect(host.querySelector('.history-detail')?.textContent).toContain('Prawdopodobieństwo G1+—')
    expect(host.querySelector('.history-detail')?.textContent).toContain('Bz + By + prędkość59/180 min')
  })

  it('expires the cached current block at the server target end even during an API error', async () => {
    vi.useFakeTimers({ now: new Date('2000-01-01T00:00:00Z') })
    const example = contractExamples.forecasts
    const forecast = example.forecasts[0]
    let available = true
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (!url.includes('/forecasts')) return exampleApi(url)
      return available ? Response.json({ ...example, generated_at_utc: '2026-12-08T14:58:50Z' })
        : new Response(null, { status: 503 })
    }))
    await act(() => root.render(<App />))
    await select('mode', 'api')
    expect(host.querySelector('.forecast-panel')?.textContent).toContain('Poniżej progu')

    available = false
    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(host.textContent).toContain('Magazyn prognoz jest niedostępny (503).')
    expect(host.textContent).toContain('Dane z ostatniej udanej odpowiedzi')
    expect(host.querySelector('.forecast-panel')?.textContent).toContain('Poniżej progu')

    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(host.textContent).toContain('Brak bieżącej prognozy.')
    expect(host.querySelectorAll('.forecast-table tbody tr')).toHaveLength(example.forecasts.length)
    await navigate(`#/historia?blok=${encodeURIComponent(forecast.forecast_time_utc)}`)
    expect(host.querySelector('.history-detail')?.textContent).toContain('Zakończona')
  })

  it('drops an obsolete forecast request on mode change, times out and retries to an empty success', async () => {
    vi.useFakeTimers()
    const pending: Array<{ signal?: AbortSignal | null; resolve: (response: Response) => void }> = []
    const fetcher = vi.fn((_url: string, options?: RequestInit) => new Promise<Response>((resolve) => {
      pending.push({ resolve, signal: options?.signal })
    }))
    vi.stubGlobal('fetch', fetcher)
    await act(() => root.render(<App />))
    await navigate('#/historia')
    await select('mode', 'api')
    expect(host.textContent).toContain('Pobieranie danych')
    expect(host.textContent).not.toContain('Brak prognoz.')

    await select('mode', 'simulation')
    expect(pending[0].signal?.aborted).toBe(true)
    await apply('run_id', ' storm+1 ')
    await act(() => pending[0].resolve(forecastResponse()))
    expect(host.querySelector('.forecast-table')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(pending[1].signal?.aborted).toBe(true)
    expect(host.textContent).toContain('API nie odpowiedziało')
    expect(host.textContent).not.toContain('Brak prognoz.')

    await act(() => host.querySelector<HTMLButtonElement>('.api-notice button')!.click())
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      '/api/v1/forecasts?limit=8',
      '/api/v1/forecasts?limit=8&run_id=storm%2B1',
      '/api/v1/forecasts?limit=8&run_id=storm%2B1',
    ])
    await act(() => pending[2].resolve(Response.json({ ...contractExamples.forecasts, forecasts: [] })))
    expect(host.textContent).toContain('Połączono z API.')
    expect(host.textContent).toContain('Brak prognoz.')
    expect(host.textContent).not.toContain('API nie odpowiedziało')

    await select('mode', 'api')
    expect(window.location.hash).toBe('#/historia')
    expect(fetcher.mock.lastCall?.[0]).toBe('/api/v1/forecasts?limit=8')
    expect(host.textContent).not.toContain('Dane symulowane')
    expect(host.textContent).toContain('Pobieranie danych')
    expect(host.textContent).not.toContain('Brak prognoz.')
    await act(() => pending[3].resolve(forecastResponse()))
    expect(host.querySelectorAll('.forecast-table tbody tr')).toHaveLength(3)
  })

  it('keeps the forecast link source and includes only readings available in the exclusive input window', async () => {
    const runId = 'storm+1'
    const forecast = contractExamples.forecasts.forecasts[0]
    const start = forecast.forecast_time_utc
    const sample = contractExamples.measurements.mag[0]
    const fetcher = vi.fn(async (url: string) => {
      if (url.includes('/forecasts')) return Response.json({
        ...contractExamples.forecasts, forecasts: [{ ...forecast, is_simulated: true, run_id: runId }],
      })
      return Response.json({ ...contractExamples.measurements, plasma: [], mag: [
        { ...sample, event_id: 'before', measurement_time_utc: '2026-12-08T08:59:59Z', received_at_utc: start },
        { ...sample, event_id: 'boundary', measurement_time_utc: '2026-12-08T09:00:00Z', received_at_utc: start,
          is_simulated: true, run_id: runId, source: 'available-at-start' },
        { ...sample, event_id: 'late' },
        { ...sample, event_id: 'end', measurement_time_utc: start, received_at_utc: start },
      ] })
    })
    vi.stubGlobal('fetch', fetcher)
    window.history.replaceState(null, '', '#/historia?run_id=storm%2B1')
    await act(() => root.render(<App />))
    expect(host.querySelector<HTMLSelectElement>('select[name="mode"]')?.value).toBe('simulation')
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual(['/api/v1/forecasts?limit=8&run_id=storm%2B1'])
    expect(host.querySelector('.history-detail')?.textContent).toContain(`Symulacja${runId}`)
    const link = host.querySelector<HTMLAnchorElement>('.history-detail a')!
    expect(new URLSearchParams(link.hash.split('?')[1]).get('run_id')).toBe(runId)
    await navigate(link.hash)

    expect(fetcher.mock.lastCall?.[0]).toBe('/api/v1/measurements?hours=3&end_utc=2026-12-08T12%3A00%3A00Z&run_id=storm%2B1')
    expect(host.textContent).toContain('Okno wejściowe prognozy')
    expect(host.querySelector<HTMLInputElement>('input[type=range]')?.max).toBe('0')
    expect(host.querySelector('.sample-details')?.textContent).toContain('available-at-start')
    expect(host.querySelector<HTMLAnchorElement>('.range-controls .text-link')?.hash).toBe('#/pomiary?run_id=storm%2B1')
  })
})
