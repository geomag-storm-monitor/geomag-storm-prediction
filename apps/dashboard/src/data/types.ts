export type Metric = 'bz' | 'speed' | 'density'

// Times use whole UTC minutes since the Unix epoch.
export type Sample = {
  minute: number
  received: number
  values: Record<Metric, number | null>
}

export type Forecast = {
  start: number
  probability: number | null
  unavailableReason?: string
}

export type DashboardData = {
  forecasts: Forecast[]
  samples: Sample[]
  now: number
  interrupted: boolean
  alertThreshold: number
  modelVersion: string
  source: string
}
