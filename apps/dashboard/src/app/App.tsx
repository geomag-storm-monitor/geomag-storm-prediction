import { useEffect, useRef, useState } from 'react'
import { DemoControls } from '../components/DemoControls'
import { Icon, type IconName } from '../components/Icon'
import { Time } from '../components/Time'
import { useDemoDashboard } from '../data/useDemoDashboard'
import { forecastBlockId } from '../lib/navigation'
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
  const block = new URLSearchParams(query).get('blok')
  return { view, block: block === null ? undefined : Number(block) }
}

export default function App() {
  const [route, setRoute] = useState(readRoute)
  const main = useRef<HTMLElement>(null)
  const { data, scenario, active, finished, changeScenario, togglePlayback, restart } = useDemoDashboard()
  const block = data.forecasts.find(({ start }) => forecastBlockId(start) === route.block)?.start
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
          <span className="demo-badge"><i aria-hidden="true" />DEMO · dane symulowane</span>
          <span className="topbar-clock" title="Czas symulacji"><Icon name="clock" /><Time minute={data.now} /></span>
        </div>
      </header>
      <main className="workspace" id="main" tabIndex={-1} ref={main}>
        <div className="page-heading">
          <div><h1>{view.title}</h1><p>{view.description}</p></div>
        </div>
        <DemoControls scenario={scenario} active={active} finished={finished} onScenarioChange={changeScenario}
          onToggle={togglePlayback} onRestart={restart} />
        <div className="view" key={`${route.view}:${block ?? ''}`}>
          {route.view === 'przeglad' && <Overview {...data} />}
          {route.view === 'pomiary' && <Measurements samples={data.samples} now={data.now} source={data.source} block={block} />}
          {route.view === 'historia' && <History {...data} block={block} />}
        </div>
      </main>
    </div>
  )
}
