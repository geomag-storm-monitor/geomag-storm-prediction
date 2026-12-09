import { useEffect, useRef, useState } from 'react'
import { DemoControls } from '../components/DemoControls'
import { Icon, type IconName } from '../components/Icon'
import { Time } from '../components/Time'
import { useDemoDashboard } from '../data/useDemoDashboard'
import { resolveForecastBlock } from '../lib/navigation'
import { ApiDashboard } from '../views/ApiDashboard'
import { History } from '../views/History'
import { Measurements } from '../views/Measurements'
import { Overview } from '../views/Overview'

const views = {
  przeglad: { label: 'Przegląd', title: 'Pogoda kosmiczna', description: 'Prognoza G1+ i ostatnie pomiary wiatru słonecznego.', icon: 'overview' },
  pomiary: { label: 'Pomiary', title: 'Pomiary wiatru słonecznego', description: 'Pole magnetyczne i parametry plazmy w czasie UTC.', icon: 'measurements' },
  historia: { label: 'Historia', title: 'Historia prognoz', description: 'Wyniki prognoz aplikacji i okresy bez wyniku.', icon: 'history' },
} as const satisfies Record<string, { label: string; title: string; description: string; icon: IconName }>

type View = keyof typeof views
const viewKeys = Object.keys(views) as View[]

function readRoute() {
  const [path, query] = window.location.hash.slice(2).split('?')
  const view = viewKeys.find((key) => key === path) ?? 'przeglad'
  const params = new URLSearchParams(query)
  return { view, block: params.get('blok'), runId: params.get('run_id') }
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
  const [mode, setMode] = useState<'demo' | 'api'>('demo')
  const main = useRef<HTMLElement>(null)
  const demo = mode === 'demo'
  const { data, scenario, active, finished, changeScenario, togglePlayback, restart } = useDemoDashboard(demo)
  const block = resolveForecastBlock(data.forecasts, route.block)
  const view = views[route.view]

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
        <a href="#/przeglad" className="brand" aria-label="Pogoda kosmiczna — przejdź do przeglądu" title="Pogoda kosmiczna"><Icon name="orbit" /></a>
        <nav className="navigation" aria-label="Nawigacja główna">
          {viewKeys.map((key) => (
            <a key={key} href={`#/${key}`} aria-current={key === route.view ? 'page' : undefined}>
              <Icon name={views[key].icon} /><span>{views[key].label}</span>
            </a>
          ))}
        </nav>
      </aside>
      <header className="topbar">
        <div className="topbar-title"><Icon name={view.icon} />{view.label}</div>
        <div className="topbar-status">
          <label className="select-field">Tryb
            <select name="mode" value={mode} onChange={(event) => setMode(event.target.value === 'api' ? 'api' : 'demo')}>
              <option value="demo">Demo</option><option value="api">API</option>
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
          <div><h1>{view.title}</h1><p>{view.description}</p></div>
        </div>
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
        ) : <ApiDashboard {...route} />}
      </main>
    </div>
  )
}
