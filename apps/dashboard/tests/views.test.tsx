import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Chart } from '../src/components/Chart'
import { contractExamples } from '../src/data/contractExamples'
import { adaptDashboard } from '../src/data/dashboardAdapter'
import { demoResponses, initialMinute } from '../src/data/demo'
import { History } from '../src/views/History'
import { Overview } from '../src/views/Overview'

describe('measurement charts', () => {
  it('breaks a series at invalid quality while preserving other readings', () => {
    const snapshot = adaptDashboard(contractExamples)
    const [sample] = snapshot.plasma
    const points = [0, 1, 2, 4].map((offset) => ({
      ...sample, event_id: String(offset), minute: sample.minute + offset, quality: offset === 1 ? 2 : 0,
    }))
    const html = renderToStaticMarkup(<Chart samples={points} metric="speed" start={sample.minute}
      end={sample.minute + 5} gapAfterMinutes={snapshot.latest.staleAfterMinutes} />)

    expect(html).toMatch(/class="chart-series" d="M0\.00,[^"]* M256\.00,[^"]* L512\.00,/)
    expect(html).toContain('<rect')
  })
})

describe('forecast views', () => {
  it('shows that there is no current forecast when the history is nonempty', () => {
    const snapshot = adaptDashboard(contractExamples)
    const forecasts = snapshot.forecasts.map((forecast) => ({ ...forecast, is_current: false }))
    const html = renderToStaticMarkup(<Overview {...snapshot} forecasts={forecasts} interrupted={false} />)

    expect(html).toContain('Brak bieżącej prognozy.')
    expect(html).toContain('Ostatnie prognozy')
    expect(html).toContain('3,4%')
  })

  it('renders zero probability and unavailable forecasts separately from an empty history', () => {
    const scenario = adaptDashboard(demoResponses('missing-bz', initialMinute))
    const history = renderToStaticMarkup(<History {...scenario} />)
    const empty = renderToStaticMarkup(<History {...adaptDashboard(demoResponses('empty', initialMinute))} />)

    expect(history).toMatch(/<td>0\s?%<\/td>/)
    expect(history).toContain('Niewystarczające dane')
    expect(empty).toContain('Brak prognoz.')
    expect(empty).not.toContain('<table')
  })
})

