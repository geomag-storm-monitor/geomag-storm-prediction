import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import v3Example from '../../../packages/contracts/examples/forecast_kp_g1_v3.json'
import { Chart } from '../src/components/Chart'
import type { ForecastRecord } from '../src/data/api-v1'
import { contractExamples } from '../src/data/contractExamples'
import { adaptDashboard } from '../src/data/dashboardAdapter'
import { demoResponses, initialMinute } from '../src/data/demo'
import { History } from '../src/views/History'
import { CurrentForecastPanel, Overview } from '../src/views/Overview'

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
  const snapshot = adaptDashboard(contractExamples)
  const latest = snapshot.forecasts[0]
  if (latest.feature_version !== 'kp-features-v4' || !latest.features) throw new Error('Expected a v4 example')
  const v4 = { ...latest, features: latest.features }

  it.each([
    [59, 180, ['Bz + By + prędkość']],
    [180, 59, ['Gęstość + prędkość']],
    [59, 59, ['Bz + By + prędkość', 'Gęstość + prędkość']],
  ] as const)('explains unavailable forecasts with %i and %i joint minutes', (newell, pressure, deficient) => {
    const forecast = {
      ...v4, status: 'insufficient_data', probability_g1_plus: null, above_threshold: null,
      features: { ...v4.features, bz_minutes: 180, plasma_minutes: 180, newell_minutes: newell, pressure_minutes: pressure },
    } as const
    const views = [
      <CurrentForecastPanel key="overview" forecast={forecast} api />,
      <History key="history" forecasts={[forecast]} forecastNow={snapshot.forecastNow} api />,
    ]
    for (const view of views) {
      const html = renderToStaticMarkup(view)
      const rows = html.split('<div class="coverage-row">').slice(1)
      expect(rows.filter((row) => row.includes('Brakuje 1 min do minimum.'))
        .map((row) => row.match(/<label[^>]*>([^<]+)<\/label>/)?.[1])).toEqual(deficient)
      expect(html).toContain(`${newell}/180 min`)
      expect(html).toContain(`${pressure}/180 min`)
      expect(html).toContain('Niewystarczające dane')
      expect(html).not.toContain('probability-scale')
    }
  })

  it('displays the threshold decision from the record at 60/60 minutes', () => {
    const forecast = {
      ...v4, status: 'forecast', probability_g1_plus: v4.threshold, above_threshold: true,
      features: { ...v4.features, newell_minutes: 60, pressure_minutes: 60 },
    } as const
    const html = renderToStaticMarkup(<CurrentForecastPanel forecast={forecast} api />)
    expect(html).toContain('Przekroczenie progu')
    expect(html).toMatch(/class="forecast-value">14\s?%/)
    expect(html.match(/60\/180 min/g)).toHaveLength(2)
    expect(html).not.toContain('Brakuje')
  })

  it('shows v3 coverage in mixed history and gives a fallback for an unknown version', () => {
    const legacy = { ...v3Example, is_current: false } as ForecastRecord
    const [older] = adaptDashboard({ ...contractExamples, forecasts: {
      ...contractExamples.forecasts, forecasts: [legacy],
    } }).forecasts
    const history = renderToStaticMarkup(<History forecasts={[v4, older]} block={older} forecastNow={snapshot.forecastNow} />)
    expect(history).toContain('kp-g1-v3')
    expect(history).toContain('174/180 min')
    expect(history).toMatch(/11\s?%/)
    const unsupported = renderToStaticMarkup(<CurrentForecastPanel forecast={{
      ...v4, feature_version: 'kp-features-v5', features: null,
    }} api />)
    expect(unsupported).toContain('Pokrycie niedostępne dla wersji cech kp-features-v5.')
    expect(unsupported).toContain('Poniżej progu')
  })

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
