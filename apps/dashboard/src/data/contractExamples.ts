import forecasts from '../../../../packages/contracts/examples/api/forecasts.json'
import measurements from '../../../../packages/contracts/examples/api/measurements.json'
import latest from '../../../../packages/contracts/examples/api/measurements_latest.json'
import type { DashboardResponses } from './dashboardAdapter'

// JSON imports widen literal fields. The shared contracts test these versioned examples.
export const contractExamples: DashboardResponses = {
  measurements: measurements as DashboardResponses['measurements'],
  latest: latest as DashboardResponses['latest'],
  forecasts: forecasts as DashboardResponses['forecasts'],
}

