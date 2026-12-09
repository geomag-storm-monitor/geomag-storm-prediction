import { useEffect, useRef, useState } from 'react'
import { DemoControls } from '../components/DemoControls'
import { Icon, type IconName } from '../components/Icon'
import { Time } from '../components/Time'
import { useDemoDashboard } from '../data/useDemoDashboard'
import { dashboardHref, resolveForecastBlock } from '../lib/navigation'
import { ApiDashboard } from '../views/ApiDashboard'
import { History } from '../views/History'
import { Measurements } from '../views/Measurements'
import { Overview } from '../views/Overview'

const views = {
  przeglad: { label: 'Przegląd', description: 'Prognoza G1+ i ostatnie pomiary wiatru słonecznego.', icon: 'overview' },
  pomiary: { label: 'Pomiary', description: 'Pole magnetyczne i parametry plazmy w czasie UTC.', icon: 'measurements' },
  historia: { label: 'Historia', description: 'Wyniki prognoz aplikacji i okresy bez wyniku.', icon: 'history' },
} as const satisfies Record<string, { label: string; description: string; icon: IconName }>

type View = keyof typeof views
type Mode = 'demo' | 'api' | 'simulation'
const viewKeys = Object.keys(views) as View[]

function readRoute() {
  const [path, query] = window.location.hash.slice(2).split('?')
  const view = viewKeys.find((key) => key === path) ?? 'przeglad'
  const params = new URLSearchParams(query)
  return { view, block: params.get('blok'), runId: params.get('run_id')?.trim() || null }
}

function currentMinute() {
  return Math.floor(Date.now() / 60_000)
}

function ApiClock() {
  const [minute, setMinute] = useState(currentMinute)

  useEffect(() => {
    const timer = setInterval(() => setMinute(currentMinute()), 1_000)
    return () => clearInterval(timer)
  }, [])

  return <Time minute={minute} />
}

export default function App() {
  const [route, setRoute] = useState(readRoute)
  const [selectedMode, setSelectedMode] = useState<Mode>(() => route.runId ? 'simulation' : 'demo')
  const mode = route.runId ? 'simulation' : selectedMode
  const main = useRef<HTMLElement>(null)
  const demo = mode === 'demo'
  const { data, scenario, active, finished, changeScenario, togglePlayback, restart } = useDemoDashboard(demo)
  const block = resolveForecastBlock(data.forecasts, route.block)
  const view = views[route.view]

  function setLocation(href: string) {
    if (window.location.hash === href) return
    window.history.pushState(null, '', href)
    setRoute(readRoute())
  }

  function changeMode(mode: Mode) {
    setSelectedMode(mode)
    setLocation(dashboardHref(route.view))
  }

  useEffect(() => {
    function onNavigate() {
      setRoute(readRoute())
      main.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }

    window.addEventListener('hashchange', onNavigate)
    return () => window.removeEventListener('hashchange', onNavigate)
  }, [])

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main" onClick={(event) => { event.preventDefault(); main.current?.focus() }}>Przejdź do treści</a>
      <aside className="sidebar">
        <a href={dashboardHref('przeglad', route.runId)} className="brand" aria-label="Geomag — przejdź do przeglądu" title="Geomag"><Icon name="orbit" /></a>
        <nav className="navigation" aria-label="Nawigacja główna">
          {viewKeys.map((key) => (
            <a key={key} href={dashboardHref(key, route.runId)} aria-current={key === route.view ? 'page' : undefined}>
              <Icon name={views[key].icon} /><span>{views[key].label}</span>
            </a>
          ))}
        </nav>
      </aside>
      <header className="topbar">
        <div className="topbar-title"><Icon name={view.icon} />Geomag</div>
        <div className="topbar-status">
          <label className="select-field">Tryb
            <select name="mode" value={mode} onChange={(event) => changeMode(event.target.value as Mode)}>
              <option value="demo">Demo</option><option value="api">API</option><option value="simulation">Symulacja</option>
            </select>
          </label>
          {demo && <span className="demo-badge"><i aria-hidden="true" />Dane demo</span>}
          <span className="topbar-clock" title={demo ? 'Czas scenariusza' : 'Aktualny czas UTC'}>
            <Icon name="clock" />{demo ? <Time minute={data.now} /> : <ApiClock />}
          </span>
        </div>
      </header>
      <main className="workspace" id="main" tabIndex={-1} ref={main}>
        <div className="page-heading">
          <div><h1>{view.label}</h1><p>{view.description}</p></div>
        </div>
        {mode === 'simulation' && (
          <form className="demo-controls" onSubmit={(event) => {
            event.preventDefault()
            const runId = String(new FormData(event.currentTarget).get('run_id') ?? '').trim()
            if (runId && runId !== route.runId) setLocation(dashboardHref(route.view, runId))
          }}>
            <div className="api-window-form">
              <label className="select-field">Identyfikator symulacji
                <input key={route.runId} name="run_id" className="control-input" defaultValue={route.runId ?? ''} required />
              </label>
              <button type="submit" className="control-primary">Pokaż symulację</button>
            </div>
            <span className="simulation-status" role="status">{route.runId
              ? <><strong>Dane symulowane</strong> · {route.runId}</>
              : 'Wpisz identyfikator przebiegu podany przez symulator.'}</span>
          </form>
        )}
        {demo ? (
          <>
            <DemoControls scenario={scenario} active={active} finished={finished} onScenarioChange={changeScenario}
              onToggle={togglePlayback} onRestart={restart} />
            <div className="view" key={`${route.view}:${scenario}:${route.block ?? ''}`}>
              {route.view === 'przeglad' && <Overview {...data} />}
              {route.view === 'pomiary' && <Measurements {...data} block={block} requestedBlock={route.block !== null} />}
              {route.view === 'historia' && <History {...data} block={block} />}
            </div>
          </>
        ) : (mode === 'api' || route.runId) && <ApiDashboard key={route.runId ?? ''} {...route} />}
      </main>
    </div>
  )
}
