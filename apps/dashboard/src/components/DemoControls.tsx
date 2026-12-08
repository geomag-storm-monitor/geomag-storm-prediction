import { scenarios, type Scenario } from '../data/demo'
import { Icon } from './Icon'

const scenarioKeys = Object.keys(scenarios) as Scenario[]

export function DemoControls({ scenario, active, finished, onScenarioChange, onToggle, onRestart }: {
  scenario: Scenario
  active: boolean
  finished: boolean
  onScenarioChange: (scenario: Scenario) => void
  onToggle: () => void
  onRestart: () => void
}) {
  return (
    <section className="demo-controls" aria-label="Sterowanie symulacją">
      <label className="scenario-field">
        <span id="scenario-label"><Icon name="signal" />Scenariusz demo</span>
        <select aria-labelledby="scenario-label" value={scenario} onChange={(event) => onScenarioChange(event.target.value as Scenario)}>
          {scenarioKeys.map((key) => <option value={key} key={key}>{scenarios[key].name}</option>)}
        </select>
      </label>
      <div className="playback">
        <span className="playback-status" role="status">{finished ? 'Zakończono' : active ? 'Odtwarzanie' : 'Wstrzymano'}</span>
        <button type="button" className="control-primary" onClick={onToggle}><Icon name={active ? 'pause' : 'play'} />{active ? 'Pauza' : 'Odtwórz'}</button>
        <button type="button" className="control-icon" onClick={onRestart} aria-label="Zacznij symulację od początku" title="Restart symulacji"><Icon name="reset" /></button>
      </div>
    </section>
  )
}
