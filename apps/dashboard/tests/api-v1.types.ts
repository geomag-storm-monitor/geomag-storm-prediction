import type {
  ForecastRecord,
  ForecastsQuery,
  ForecastsResponse,
  LatestMeasurementsQuery,
  LatestMeasurementsResponse,
  MagneticMeasurement,
  MeasurementsQuery,
  MeasurementsResponse,
  PlasmaMeasurement,
} from '../src/data/api-v1'

// Representative records from packages/contracts/examples/api.
const mag = {
  schema_version: 'measurement-v1',
  event_id: 'SOLAR1:mag:2026-12-08T12:00:00Z:live',
  kind: 'mag',
  measurement_time_utc: '2026-12-08T12:00:00Z',
  received_at_utc: '2026-12-08T12:04:00Z',
  source: 'SOLAR1',
  bz_gsm_nt: -1.1,
  quality: 0,
  is_simulated: false,
  run_id: null,
} satisfies MagneticMeasurement

const plasma = {
  schema_version: 'measurement-v1',
  event_id: 'SOLAR1:plasma:2026-12-08T11:50:00Z:live',
  kind: 'plasma',
  measurement_time_utc: '2026-12-08T11:50:00Z',
  received_at_utc: '2026-12-08T11:55:00Z',
  source: 'SOLAR1',
  speed_km_s: 441,
  density_cm3: 7.2,
  quality: 0,
  is_simulated: false,
  run_id: null,
} satisfies PlasmaMeasurement

const missingBz = {
  ...mag,
  event_id: 'SOLAR1:mag:2026-12-08T11:59:00Z:live',
  measurement_time_utc: '2026-12-08T11:59:00Z',
  bz_gsm_nt: null,
} satisfies MagneticMeasurement

const response = { generated_at_utc: '2026-12-08T12:05:00Z' } as const

export const measurements = {
  ...response,
  mag: [missingBz, mag],
  plasma: [plasma],
} satisfies MeasurementsResponse

export const latestMeasurements = {
  ...response,
  stale_after_seconds: 600,
  mag: { measurement: mag, is_stale: false },
  plasma: { measurement: plasma, is_stale: true },
} satisfies LatestMeasurementsResponse

export const withoutMagnetometer = {
  ...latestMeasurements,
  mag: { measurement: null, is_stale: true },
} satisfies LatestMeasurementsResponse

const forecast = {
  schema_version: 'forecast-v1',
  event_id: 'kp-g1-v1:2026-12-08T12:00:00Z:live',
  forecast_time_utc: '2026-12-08T12:00:00Z',
  target_end_utc: '2026-12-08T15:00:00Z',
  issued_at_utc: '2026-12-08T12:00:20Z',
  status: 'forecast',
  probability_g1_plus: 0.034,
  threshold: 0.081113,
  above_threshold: false,
  model_version: 'kp-g1-v1',
  feature_version: 'kp-features-v2',
  features: {
    bz_gsm_mean_nt: 0.8,
    bz_minutes: 176,
    speed_mean_km_s: 498.2,
    speed_minutes: 174,
    density_mean_cm3: 0.9,
    density_minutes: 174,
    bz_min_nt: -3.1,
    bz_negative_minutes: 62,
    bz_recent_60_mean_nt: 1.4,
    bz_recent_60_minutes: 59,
  },
  sources: ['SOLAR1'],
  is_simulated: false,
  run_id: null,
  is_current: true,
} satisfies ForecastRecord

const insufficientData = {
  ...forecast,
  event_id: 'kp-g1-v1:2026-12-08T06:00:00Z:live',
  forecast_time_utc: '2026-12-08T06:00:00Z',
  target_end_utc: '2026-12-08T09:00:00Z',
  issued_at_utc: '2026-12-08T06:00:20Z',
  status: 'insufficient_data',
  probability_g1_plus: null,
  above_threshold: null,
  features: { ...forecast.features, bz_recent_60_mean_nt: null, bz_recent_60_minutes: 0 },
  is_current: false,
} satisfies ForecastRecord

export const forecasts = {
  ...response,
  forecasts: [forecast, insufficientData],
} satisfies ForecastsResponse

export const emptyForecasts = { ...response, forecasts: [] } satisfies ForecastsResponse
export const zeroProbability = { ...forecast, probability_g1_plus: 0 } satisfies ForecastRecord

export const simulatedMag = {
  ...mag,
  event_id: 'simulator:mag:2026-12-08T12:00:00Z:demo-1',
  source: 'simulator',
  is_simulated: true,
  run_id: 'demo-1',
} satisfies MagneticMeasurement

export const forecastInputQuery = {
  hours: 3,
  end_utc: forecast.forecast_time_utc,
} satisfies MeasurementsQuery
export const latestQuery = { run_id: simulatedMag.run_id } satisfies LatestMeasurementsQuery
export const forecastQuery = { limit: 8 } satisfies ForecastsQuery

// @ts-expect-error The magnetic series accepts magnetic records only.
export const wrongSeries = { ...measurements, mag: [plasma] } satisfies MeasurementsResponse

// @ts-expect-error An unavailable forecast must have a null probability.
export const wrongProbability = { ...insufficientData, probability_g1_plus: 0 } satisfies ForecastRecord

// @ts-expect-error An unavailable forecast must have a null threshold decision.
export const wrongDecision = { ...insufficientData, above_threshold: false } satisfies ForecastRecord

// @ts-expect-error A missing measurement must be marked stale.
export const wrongFreshness = { ...latestMeasurements, mag: { measurement: null, is_stale: false } } satisfies LatestMeasurementsResponse

// @ts-expect-error A simulated record requires a run ID.
export const missingRunId = { ...simulatedMag, run_id: null } satisfies MagneticMeasurement

// @ts-expect-error Query timestamps use the API's UTC Z format.
export const wrongTime = { end_utc: '2026-12-08T12:00:00+01:00' } satisfies MeasurementsQuery
