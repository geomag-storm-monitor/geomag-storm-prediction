# API responses

The format the API and the dashboard agree on. The [backend](../../apps/api/README.md) serves these paths. The [examples](examples/api/) contain illustrative values, not measurements or model outputs.

## Common rules

- Paths start with `/api/v1`. Responses are UTF-8 JSON. An incompatible change needs a new path version.
- Records are the [Kafka messages](README.md) with the same field names, units, and values. Times are UTC in the form `2026-01-01T00:00:00Z`, and probabilities run from 0 to 1.
- A missing value is `null`, never `0`.
- `generated_at_utc` is the server time of the response. Clients compare ages with it, not with their own clock.
- Without `run_id`, responses contain only real data. With `run_id`, they contain only that simulation run.
- An invalid parameter gives status `422`; unavailable storage gives `503`.

## `GET /api/v1/measurements`

Measurements for charts. [Example](examples/api/measurements.json)

| Parameter | Meaning |
|---|---|
| `hours` | Window length, 1 to 24; default 3 |
| `end_utc` | Exclusive end of the window; default `generated_at_utc` |
| `run_id` | Simulation run |

The response has two lists, `mag` and `plasma`, of `measurement-v1` records with `measurement_time_utc` in `[end_utc − hours, end_utc)`, oldest first. The two lists have independent times.

To show the inputs of a forecast, request `hours=3` and `end_utc` equal to its `forecast_time_utc`. The list can then include records received after the forecast was issued; the model used only those with `received_at_utc` no later than `forecast_time_utc`.

## `GET /api/v1/measurements/latest`

The newest measurement of each kind. Takes `run_id`. [Example](examples/api/measurements_latest.json)

`mag` and `plasma` each hold:

| Field | Meaning |
|---|---|
| `measurement` | The `measurement-v1` record with the newest `measurement_time_utc`, or `null` if there is none |
| `is_stale` | `true` without a record, or when it was measured more than `stale_after_seconds` before `generated_at_utc` |

`stale_after_seconds` is 600.

## `GET /api/v1/forecasts`

Current and past forecasts. [Example](examples/api/forecasts.json)

| Parameter | Meaning |
|---|---|
| `limit` | Number of 3-hour blocks, 1 to 100; default 8 |
| `run_id` | Simulation run |

`forecasts` lists `forecast-v1` records, newest `forecast_time_utc` first, each with one added field: `is_current`, true while `generated_at_utc` is before `target_end_utc`. The list has one record per block; if two model versions forecast a block, it is the one issued last. The list is empty when no forecast has been received.

## Client rules

- Take `threshold` and `above_threshold` from the record; do not define another threshold. `above_threshold` is a model output, not an alert or an observed storm.
- `status` `insufficient_data` means there is no forecast for that block. It is not a low probability.
- Show a measured value as missing when `quality` is neither `0` nor `null`, matching the model inputs.
- Interpret coverage using the record's `feature_version` and the counts in `features`. With `kp-features-v3` and `kp-features-v4`, `newell_minutes` counts minutes with Bz, By and speed together. `pressure_minutes` counts minutes with density and speed together. The v3 and v4 models require at least 60 of 180 input minutes in each group. Historical `kp-features-v2` records provide `bz_minutes` without these joint counts.
- Mark simulated records, `is_simulated: true`, in the interface.
- Refresh by requesting again every 60 seconds. A failed request means the shown data may be out of date. There is no WebSocket yet.
- In development, the API listens on `http://localhost:8000` and the dashboard development server forwards `/api` to it.

## Open points

- The [simulator](../../apps/simulator/README.md) prints the `run_id` of a run. No endpoint lists runs.
- No alert endpoint exists, because there are no alert messages yet.
