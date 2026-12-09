import { useEffect, useState } from 'react'
import { ApiRequestNotice } from '../components/ApiRequestNotice'
import { MeasurementCards } from '../components/MeasurementCards'
import { Panel } from '../components/Panel'
import type { UtcTimestamp } from '../data/api-v1'
import { toMinute } from '../data/dashboardAdapter'
import { forecastsUrl, getForecasts } from '../data/forecastsApi'
import { getLatestMeasurements, getMeasurements, latestMeasurementsUrl, measurementsUrl, utcWindowEnd } from '../data/measurementsApi'
import { blockMinutes, currentForecast, measurementStaleMinutes, readingsInWindow } from '../data/selectors'
import { useApiRequest } from '../data/useApiRequest'
import { resolveForecastBlock } from '../lib/navigation'
import { History } from './History'
import { MeasurementCharts } from './Measurements'
import { CurrentForecastPanel, RecentForecasts } from './Overview'

export function ApiDashboard({ view, block, runId }: {
  view: 'przeglad' | 'pomiary' | 'historia'
  block: string | null
  runId: string | null
}) {
  const [selectedRun, setSelectedRun] = useState(runId ?? '')
  const [hours, setHours] = useState(3)
  const [fixedEnd, setFixedEnd] = useState<UtcTimestamp>()
  const source = (block ? runId : selectedRun) || undefined
  const blockEnd = block && utcWindowEnd(block.slice(0, -1))
  const forecastEnd = blockEnd && blockEnd === block ? blockEnd : undefined

  return (
    <>
      <form className="demo-controls" onSubmit={(event) => {
        event.preventDefault()
        const nextRun = String(new FormData(event.currentTarget).get('run_id') ?? '').trim()
        setSelectedRun(nextRun)
        if (block && nextRun !== (source ?? '')) window.location.hash = `#/${view}`
      }}>
        <div className="api-window-form">
          <label className="select-field">Identyfikator symulacji (opcjonalny)
            <input key={source ?? ''} name="run_id" className="control-input" defaultValue={source} />
          </label>
          <button type="submit" className="control-primary">Wybierz źródło</button>
        </div>
        <span className="source">Źródło API <strong>{source ? `Symulacja ${source}` : 'Dane rzeczywiste'}</strong></span>
      </form>

      {view === 'pomiary' ? (
        <ApiMeasurements runId={source} hours={hours} fixedEnd={fixedEnd} forecastEnd={forecastEnd}
          invalidBlock={Boolean(block && !forecastEnd)} setHours={setHours} setFixedEnd={setFixedEnd} />
      ) : <ApiForecasts overview={view === 'przeglad'} runId={source} block={block} />}
    </>
  )
}

function ApiForecasts({ overview, runId, block }: { overview: boolean; runId?: string; block: string | null }) {
  const result = useApiRequest(forecastsUrl({ run_id: runId }), getForecasts, true)
  const { data, receivedAt } = result
  const [clock, setClock] = useState<{ response: typeof data; now: number }>()

  useEffect(() => {
    if (!data || receivedAt === undefined) return
    // Advance the server's UTC time with the monotonic browser clock.
    const serverTimeMs = Math.round(data.now * 60_000)
    const now = () => serverTimeMs + (performance.now() - receivedAt)
    let timer: ReturnType<typeof setTimeout> | undefined
    const expiries = data.forecasts.filter((forecast) => forecast.is_current)
      .map((forecast) => Math.round(forecast.end * 60_000))
    function scheduleExpiry(after: number) {
      const next = Math.min(...expiries.filter((end) => end > after))
      if (!Number.isFinite(next)) return
      timer = setTimeout(() => {
        const current = now()
        setClock({ response: data, now: current / 60_000 })
        scheduleExpiry(current)
      }, Math.max(1, Math.ceil(next - now())))
    }
    scheduleExpiry(serverTimeMs)
    return () => clearTimeout(timer)
  }, [data, receivedAt])

  const forecastNow = clock && clock.response === data ? clock.now : data?.now
  const forecasts = data && forecastNow !== undefined ? data.forecasts.map((forecast) =>
    forecast.is_current && forecast.end <= forecastNow ? { ...forecast, is_current: false } : forecast,
  ) : undefined

  return (
    <>
      <Panel title="Połączenie z API prognoz" icon="signal" className="api-forecast">
        <ApiRequestNotice label="Prognozy" storage="prognoz" result={result} />
        <p className="forecast-disclaimer">Wyniki modelu aplikacji. Oficjalne ostrzeżenia publikuje NOAA SWPC.</p>
      </Panel>
      {overview ? (
        <div className="overview-grid">
          {forecasts && <CurrentForecastPanel forecast={currentForecast(forecasts)} api />}
          <ApiOverview runId={runId} hasForecastPanel={forecasts !== undefined} />
          {forecasts && <RecentForecasts forecasts={forecasts} api />}
        </div>
      ) : forecasts && forecastNow !== undefined && (
        <History key={`${runId ?? ''}:${block ?? ''}`} forecasts={forecasts} forecastNow={forecastNow}
          block={resolveForecastBlock(forecasts, block)} api />
      )}
    </>
  )
}

function ApiOverview({ runId, hasForecastPanel }: { runId?: string; hasForecastPanel: boolean }) {
  const latest = useApiRequest(latestMeasurementsUrl({ run_id: runId }), getLatestMeasurements, true)
  const series = useApiRequest(measurementsUrl({ hours: 3, run_id: runId }), getMeasurements, true)
  const [ageTick, setAgeTick] = useState(0)
  const receivedAt = latest.receivedAt
  const elapsedMinutes = receivedAt === undefined ? 0 : Math.max(0, ageTick - receivedAt) / 60_000

  useEffect(() => {
    if (receivedAt === undefined) return
    const timer = setInterval(() => setAgeTick(performance.now()), 1_000)
    return () => clearInterval(timer)
  }, [receivedAt])

  return (
    <>
      <Panel title="Połączenie z API pomiarów" icon="signal" className={hasForecastPanel ? 'quality-panel' : 'recent-panel'}>
        <ApiRequestNotice label="Ostatnie odczyty" result={latest} />
        <ApiRequestNotice label="Wykresy" result={series} />
      </Panel>
      {(latest.data || series.data) && <MeasurementCards latest={latest.data} series={series.data}
        elapsedMinutes={elapsedMinutes} />}
    </>
  )
}

function ApiMeasurements({ runId, hours, fixedEnd, forecastEnd, invalidBlock, setHours, setFixedEnd }: {
  runId?: string
  hours: number
  fixedEnd?: UtcTimestamp
  forecastEnd?: UtcTimestamp
  invalidBlock: boolean
  setHours: (hours: number) => void
  setFixedEnd: (end?: UtcTimestamp) => void
}) {
  const [endError, setEndError] = useState(false)
  const endUtc = forecastEnd ?? fixedEnd
  const duration = forecastEnd ? blockMinutes : hours * 60
  const seriesUrl = measurementsUrl({ hours: duration / 60, end_utc: endUtc, run_id: runId })
  const series = useApiRequest(seriesUrl, getMeasurements, !endUtc)
  const end = endUtc ? toMinute(endUtc) : series.data?.now
  const start = end === undefined ? undefined : end - duration
  const window = series.data && start !== undefined && end !== undefined ? {
    start,
    end,
    mag: forecastEnd ? readingsInWindow(series.data.mag, start, end, end) : series.data.mag,
    plasma: forecastEnd ? readingsInWindow(series.data.plasma, start, end, end) : series.data.plasma,
  } : undefined

  return (
    <MeasurementCharts window={window} selectionKey={`${seriesUrl}:${Boolean(forecastEnd)}`} gapAfterMinutes={measurementStaleMinutes}
      showDate notice={<>
        <ApiRequestNotice label="Pomiary" result={series} />
        {invalidBlock && <p role="alert">Link zawiera nieprawidłowy czas bloku prognozy (UTC).</p>}
      </>}>
      {forecastEnd ? (
        <div>
          <p><strong>Okno wejściowe prognozy</strong></p>
          <p>Pomiary z trzech godzin przed początkiem bloku, odebrane najpóźniej w chwili jego rozpoczęcia.</p>
          <a className="text-link" href="#/pomiary">Zmień zakres pomiarów</a>
        </div>
      ) : <>
        <label className="select-field">Liczba godzin
          <select name="hours" value={hours} onChange={(event) => setHours(Number(event.target.value))}>
            {Array.from({ length: 24 }, (_, i) => <option value={i + 1} key={i}>{i + 1}</option>)}
          </select>
        </label>
        <form className="api-window-form" onSubmit={(event) => {
          event.preventDefault()
          const endInput = String(new FormData(event.currentTarget).get('end_utc') ?? '')
          const utc = utcWindowEnd(endInput)
          setEndError(Boolean(endInput && !utc))
          if (!endInput || utc) setFixedEnd(utc)
        }}>
          <label className="select-field">Koniec okna (UTC, opcjonalny)
            <input name="end_utc" className="control-input" type="datetime-local" step="1" defaultValue={fixedEnd?.slice(0, -1)}
              onChange={() => setEndError(false)} />
          </label>
          <button type="submit" className="control-primary">Zastosuj</button>
          {endError && <p role="alert">Podaj poprawną datę i godzinę UTC.</p>}
        </form>
      </>}
    </MeasurementCharts>
  )
}
