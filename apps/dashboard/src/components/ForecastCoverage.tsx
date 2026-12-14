import { useId } from 'react'
import type { ForecastRecord } from '../data/api-v1'
import { blockMinutes } from '../data/selectors'

// Coverage for the documented kp-features-v3 and v4 models.
const jointMinimum = 60

function CoverageRow({ label, minutes, showDeficit = false }: {
  label: string
  minutes: number
  showDeficit?: boolean
}) {
  const id = useId()
  return (
    <div className="coverage-row">
      <div>
        <label htmlFor={id}>{label}</label>
        <strong>{minutes}/{blockMinutes} min</strong>
      </div>
      <progress id={id} value={minutes} max={blockMinutes} />
      {showDeficit && minutes < jointMinimum && <p>Brakuje {jointMinimum - minutes} min do minimum.</p>}
    </div>
  )
}

export function ForecastCoverage({ forecast }: { forecast: ForecastRecord }) {
  const { feature_version: version, features, status } = forecast
  if (!features) return <p className="coverage">Pokrycie niedostępne dla wersji cech {version}.</p>
  if (version === 'kp-features-v2') {
    return (
      <div className="coverage">
        <CoverageRow label="Pokrycie Bz w oknie wejściowym" minutes={features.bz_minutes} />
      </div>
    )
  }
  const showDeficit = status === 'insufficient_data'
  return (
    <div className="coverage">
      <h3>Pokrycie w oknie wejściowym</h3>
      <p>Model wymaga co najmniej {jointMinimum} min wspólnych pomiarów w każdej grupie.</p>
      <CoverageRow label="Bz + By + prędkość" minutes={features.newell_minutes} showDeficit={showDeficit} />
      <CoverageRow label="Gęstość + prędkość" minutes={features.pressure_minutes} showDeficit={showDeficit} />
    </div>
  )
}
