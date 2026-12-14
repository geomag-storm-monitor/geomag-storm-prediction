# Data contracts

| File | Content |
|---|---|
| [src/kp.py](src/kp.py) | Historical training table and model feature names |
| [src/messages.py](src/messages.py) | Kafka topics, live message versions, and validation (standard library only) |
| [examples/](examples/) | One JSON example per message case; the values are illustrative, not measurements or model outputs |
| [api.md](api.md) | API responses for the dashboard, with examples in [examples/api/](examples/api/) |

[Ingestion](../../apps/ingestion/README.md) publishes measurement messages, [streaming](../../apps/streaming/README.md) publishes forecasts, and the [API](../../apps/api/README.md) stores and serves both. The [simulator](../../apps/simulator/README.md) publishes simulated measurements.

## Topics

| Topic | Producer | Consumer |
|---|---|---|
| `solarwind.measurements.v1` | ingestion, simulator | streaming, API |
| `solarwind.forecasts.v1` | streaming | API |

Streaming and the API read measurements independently, so each uses its own Kafka consumer group.

Messages are UTF-8 JSON and the Kafka key is `event_id`. Times are UTC in the form `2026-01-01T00:00:00Z`. Every field is required; a missing value is `null`. Adding, removing, or redefining a field needs a new schema version.

There is no alert message yet because the demo runs without notifications. `above_threshold` is a model output compared with its threshold, not an alert and not an observed storm.

## Measurement (`measurement-v1`)

Magnetic field and plasma values have separate messages because their measurement times are independent.

| Field | Meaning |
|---|---|
| `schema_version` | `measurement-v1` |
| `event_id` | `<source>:<kind>:<measurement_time_utc>:<run_id or live>` |
| `kind` | `mag` or `plasma` |
| `measurement_time_utc` | Time of the measurement at the spacecraft |
| `received_at_utc` | Time the project first received it |
| `source` | Spacecraft name from NOAA, or `simulator` |
| `bz_gsm_nt` | `mag` only: Bz in GSM coordinates, nT |
| `by_gsm_nt` | `mag` only: By in GSM coordinates, nT; added later, see below |
| `speed_km_s` | `plasma` only: proton speed, km/s |
| `density_cm3` | `plasma` only: proton density, cm⁻³ |
| `quality` | NOAA `overall_quality` unchanged; `null` for simulated data |
| `is_simulated` | `true` only for simulator data |
| `run_id` | Simulation run identifier; `null` for real data |

`by_gsm_nt` was added to `measurement-v1` for the coupling features of `kp-g1-v3` (#44) without a new schema version, because the change only adds an optional value. Producers always send it, as `null` when the value is missing. A `mag` message written before the addition has no `by_gsm_nt` field; it is still valid, and consumers read the missing field as `null`. Every other field stays required.

## Forecast (`forecast-v1`)

| Field | Meaning |
|---|---|
| `schema_version` | `forecast-v1` |
| `event_id` | `<model_version>:<forecast_time_utc>:<run_id or live>` |
| `forecast_time_utc`, `target_end_utc` | The forecast 3-hour UTC block `[t, t+3h)` |
| `issued_at_utc` | Time the forecast was computed |
| `status` | `forecast` or `insufficient_data` |
| `probability_g1_plus` | Probability from 0 to 1; `null` without a forecast, never `0` as a placeholder |
| `threshold` | Frozen probability threshold of the model |
| `above_threshold` | `probability_g1_plus >= threshold`, or `null` |
| `model_version`, `feature_version` | Versions from the model's `selection.json` |
| `features` | The model inputs from `[t−3h, t)` and valid minute counts; the fields follow `feature_version` (below) |
| `sources` | Distinct sources of the inputs; may be empty only without a forecast |
| `is_simulated`, `run_id` | Same meaning as in measurements |

`features` holds exactly the fields of the message's `feature_version` ([src/messages.py](src/messages.py)). Counts are whole minutes from 0 to 180 (60 for `bz_recent_60_minutes`); other values may be `null`. `bz_minutes` is in both versions.

| `feature_version` | Model | `features` |
|---|---|---|
| `kp-features-v2` | `kp-g1-v1` (removed in #50; stored forecasts stay valid) | `bz_gsm_mean_nt`, `speed_mean_km_s`, `density_mean_cm3`, `bz_min_nt`, `bz_recent_60_mean_nt`, `bz_minutes`, `speed_minutes`, `density_minutes`, `bz_negative_minutes`, `bz_recent_60_minutes` |
| `kp-features-v3` | `kp-g1-v3` | `newell_mean`, `newell_last60_mean`, `pressure_max_npa`, `doy_cos`, `speed_max_km_s`, `ey_max_mv_m`, `ut_cos`, `ey_mean_mv_m`, `bz_minutes`, `plasma_minutes`, `newell_minutes`, `pressure_minutes` |
| `kp-features-v4` | `kp-g1-v4` | `newell_mean`, `newell_last60_mean`, `pressure_p95_npa`, `doy_cos`, `speed_p95_km_s`, `ey_p95_mv_m`, `ut_cos`, `ey_mean_mv_m`, `bz_minutes`, `plasma_minutes`, `newell_minutes`, `pressure_minutes` |

The `kp-features-v3` fields were added on 2026-12-14 (#44) without a new schema version: a `forecast-v1` message with `kp-features-v2` stays valid, and readers that use only the common fields, such as `bz_minutes`, need no change. [Example](examples/forecast_kp_g1_v3.json)

`kp-features-v4` (#48) is `kp-features-v3` with the maxima of pressure (nPa), speed (km/s) and Ey (mV/m) replaced by the exact 0.95 percentile of the same minute values (linear interpolation, null minutes left out), so single plasma spikes do not raise them. It was added without a new schema version, like v3. [Example](examples/forecast_kp_g1_v4.json)

## Producer rules

- Ingestion reads NOAA SWPC [magnetometer](https://services.swpc.noaa.gov/json/rtsw/rtsw_mag_1m.json) and [wind](https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json) files and publishes only records with `active: true`. Several spacecraft can report the same minute.
- The files repeat recent history on every download. Publish the first received version of an `event_id` and skip later ones, so `received_at_utc` stays the first receipt time.
- NOAA fields map as follows: `bz_gsm` to `bz_gsm_nt`, `by_gsm` to `by_gsm_nt`, `proton_speed` to `speed_km_s`, `proton_density` to `density_cm3`.

## Consumer rules

- A forecast for `t` uses measurements from `[t−3h, t)` received no later than `t`.
- Real and simulated data are aggregated separately, grouped by `is_simulated` and `run_id`.
- A simulation run has no real receipt order, so it is forecast when its newest measurement starts a block and its oldest is 3 hours earlier.
- Only measurements with `quality` 0, or `null` for simulated data, enter the features.
- Deliveries can repeat; use `event_id` to avoid duplicate rows.
- The API adds `is_current`, true while the current time is before `target_end_utc`. This field is part of the [planned API response](api.md), not of the Kafka message.

## Open points

- NOAA `time_tag` values have no time zone marker. They are treated as UTC; the format notice [SCN 26-21](https://www.weather.gov/media/notification/pdf_2026/scn26-21_Data_Format_Changes_Impacting_SWPC_Products.pdf) does not state it.
- The meaning of nonzero `overall_quality` values is not confirmed, so the rule above excludes them.
- The live active source observed on 7 December 2026 was SOLAR1, while `kp-g1-v4` was trained on NASA OMNI. Its quality on SOLAR1 has no independent test yet ([kp-classifier-v4.md](../../docs/data/kp-classifier-v4.md)).

## Check

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m unittest packages.contracts.tests.test_messages
```

The API examples need only Python:

```powershell
py -3.12 -m unittest packages.contracts.tests.test_api_examples
```
