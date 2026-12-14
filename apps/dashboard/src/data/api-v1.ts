export type UtcTimestamp = `${number}-${number}-${number}T${number}:${number}:${number}Z`

type SimulationQuery = {
  run_id?: string
}

export type MeasurementsQuery = SimulationQuery & {
  /** Domyslnie 3 */
  hours?: number
  end_utc?: UtcTimestamp
}

export type LatestMeasurementsQuery = SimulationQuery

export type ForecastsQuery = SimulationQuery & {
  /** Liczba 3godzinnych blokow, domyslnie 8 */
  limit?: number
}

type SimulationMetadata =
  | { is_simulated: false; run_id: null }
  | { is_simulated: true; run_id: string }

type MeasurementFields = SimulationMetadata & {
  schema_version: 'measurement-v1'
  event_id: string
  measurement_time_utc: UtcTimestamp
  received_at_utc: UtcTimestamp
  source: string
  quality: number | null
}

export type MagneticMeasurement = MeasurementFields & {
  kind: 'mag'
  bz_gsm_nt: number | null
  by_gsm_nt?: number | null
}

export type PlasmaMeasurement = MeasurementFields & {
  kind: 'plasma'
  speed_km_s: number | null
  density_cm3: number | null
}

export type Measurement = MagneticMeasurement | PlasmaMeasurement

type ResponseMetadata = {
  /** Czas w ktorym serwer wygenerowal odpowiedz */
  generated_at_utc: UtcTimestamp
}

export type MeasurementsResponse = ResponseMetadata & {
  mag: MagneticMeasurement[]
  plasma: PlasmaMeasurement[]
}

export type LatestMeasurement<T extends Measurement> =
  | { measurement: T; is_stale: boolean }
  | { measurement: null; is_stale: true }

export type LatestMeasurementsResponse = ResponseMetadata & {
  stale_after_seconds: number
  mag: LatestMeasurement<MagneticMeasurement>
  plasma: LatestMeasurement<PlasmaMeasurement>
}

type LegacyForecastFeatures = {
  bz_gsm_mean_nt: number | null
  bz_minutes: number
  speed_mean_km_s: number | null
  speed_minutes: number
  density_mean_cm3: number | null
  density_minutes: number
  bz_min_nt: number | null
  bz_negative_minutes: number
  bz_recent_60_mean_nt: number | null
  bz_recent_60_minutes: number
}

type JointForecastFeatures = {
  newell_mean: number | null
  newell_last60_mean: number | null
  ey_mean_mv_m: number | null
  doy_cos: number | null
  ut_cos: number | null
  bz_minutes: number
  plasma_minutes: number
  newell_minutes: number
  pressure_minutes: number
}

type ForecastFeaturePayload =
  | { feature_version: 'kp-features-v2'; features: LegacyForecastFeatures }
  | { feature_version: 'kp-features-v3'; features: JointForecastFeatures & {
    pressure_max_npa: number | null
    speed_max_km_s: number | null
    ey_max_mv_m: number | null
  } }
  | { feature_version: 'kp-features-v4'; features: JointForecastFeatures & {
    pressure_p95_npa: number | null
    speed_p95_km_s: number | null
    ey_p95_mv_m: number | null
  } }
  // The HTTP reader retains the common fields of an unfamiliar feature version.
  | { feature_version: string; features: null }

type ForecastResult =
  | {
    status: 'forecast'
    probability_g1_plus: number
    above_threshold: boolean
  }
  | {
    status: 'insufficient_data'
    probability_g1_plus: null
    above_threshold: null
  }

export type ForecastRecord = SimulationMetadata & ForecastResult & ForecastFeaturePayload & {
  schema_version: 'forecast-v1'
  event_id: string
  forecast_time_utc: UtcTimestamp
  target_end_utc: UtcTimestamp
  issued_at_utc: UtcTimestamp
  threshold: number
  model_version: string
  sources: string[]
  is_current: boolean
}

export type ForecastsResponse = ResponseMetadata & {
  forecasts: ForecastRecord[]
}
