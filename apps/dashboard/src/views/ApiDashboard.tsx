import { useEffect, useState } from 'react'
import { ApiRequestNotice } from '../components/ApiRequestNotice'
import { MeasurementCards } from '../components/MeasurementCards'
import { Panel } from '../components/Panel'
import type { UtcTimestamp } from '../data/api-v1'
import { toMinute } from '../data/dashboardAdapter'
import { getLatestMeasurements, getMeasurements, latestMeasurementsUrl, measurementsUrl, utcWindowEnd } from '../data/measurementsApi'
import { measurementStaleMinutes } from '../data/selectors'
import { useApiMeasurements } from '../data/useApiMeasurements'
import { MeasurementCharts } from './Measurements'

export function ApiDashboard({ view }: { view: 'przeglad' | 'pomiary' | 'historia' }) {
  const [runId, setRunId] = useState('')
  const [hours, setHours] = useState(3)
  const [fixedEnd, setFixedEnd] = useState<UtcTimestamp>()
  const overview = view === 'przeglad'
  const source = runId || undefined

  return (
    <>
      {view !== 'historia' && (
        <form className="demo-controls" onSubmit={(event) => {
          event.preventDefault()
          setRunId(String(new FormData(event.currentTarget).get('run_id') ?? '').trim())
        }}>
          <div className="api-window-form">
            <label className="select-field">Identyfikator symulacji (opcjonalny)
              <input name="run_id" className="control-input" defaultValue={runId} />
            </label>
            <button type="submit" className="control-primary">Wybierz źródło</button>
          </div>
          <span className="source">Źródło API <strong>{runId ? `Symulacja ${runId}` : 'Pomiary rzeczywiste'}</strong></span>
        </form>
      )}

      {view !== 'pomiary' && (
        <Panel title={overview ? 'Prognoza aplikacji' : 'Historia prognoz'} icon="forecast" className="api-forecast">
          <p className="empty-state">Prognozy z API są jeszcze niedostępne.</p>
        </Panel>
      )}

      {overview && <ApiOverview runId={source} />}
      {view === 'pomiary' && <ApiMeasurements runId={source} hours={hours} fixedEnd={fixedEnd}
        setHours={setHours} setFixedEnd={setFixedEnd} />}
    </>
  )
}

function ApiOverview({ runId }: { runId?: string }) {
  const latest = useApiMeasurements(latestMeasurementsUrl({ run_id: runId }), getLatestMeasurements, true)
  const series = useApiMeasurements(measurementsUrl({ hours: 3, run_id: runId }), getMeasurements, true)
  const [ageTick, setAgeTick] = useState(0)
  const receivedAt = latest.receivedAt
  const elapsedMinutes = receivedAt === undefined ? 0 : Math.max(0, ageTick - receivedAt) / 60_000

  useEffect(() => {
    if (receivedAt === undefined) return
    const timer = setInterval(() => setAgeTick(performance.now()), 1_000)
    return () => clearInterval(timer)
  }, [receivedAt])

  return (
    <div className="overview-grid">
      <Panel title="Połączenie z API" icon="signal" className="recent-panel">
        <ApiRequestNotice label="Ostatnie odczyty" result={latest} />
        <ApiRequestNotice label="Wykresy" result={series} />
      </Panel>
      {(latest.data || series.data) && <MeasurementCards latest={latest.data} series={series.data}
        elapsedMinutes={elapsedMinutes} />}
    </div>
  )
}

function ApiMeasurements({ runId, hours, fixedEnd, setHours, setFixedEnd }: {
  runId?: string
  hours: number
  fixedEnd?: UtcTimestamp
  setHours: (hours: number) => void
  setFixedEnd: (end?: UtcTimestamp) => void
}) {
  const [endError, setEndError] = useState(false)
  const seriesUrl = measurementsUrl({ hours, end_utc: fixedEnd, run_id: runId })
  const series = useApiMeasurements(seriesUrl, getMeasurements, !fixedEnd)
  const end = fixedEnd ? toMinute(fixedEnd) : series.data?.now
  const window = series.data && end !== undefined ? { ...series.data, start: end - hours * 60, end } : undefined

  return (
    <MeasurementCharts window={window} selectionKey={seriesUrl} gapAfterMinutes={measurementStaleMinutes}
      showDate notice={<ApiRequestNotice label="Pomiary" result={series} />}>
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
    </MeasurementCharts>
  )
}
