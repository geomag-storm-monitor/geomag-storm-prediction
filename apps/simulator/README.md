# Simulator

Publishes synthetic solar wind to `solarwind.measurements.v1`, marked `is_simulated: true` with `source: "simulator"` and a `run_id`. [Streaming](../streaming/README.md) forecasts each complete run.

| Scenario | Data | Forecast of `kp-g1-v1` |
|---|---|---|
| `quiet` | Bz near +1 nT, By near +2 nT, 400 km/s, 5 cm⁻³ | about 0.3%, below the threshold |
| `storm` | Bz near −15 nT, By near −6 nT, 650 km/s, 15 cm⁻³ | about 99%, above the threshold |
| `gap` | Quiet values that stop 90 minutes before the block | `insufficient_data` |

The forecasts were computed on 2026-12-09 with seeds 0 to 2. They show how this model reacts to these made-up values, not how well it predicts storms.

A run is published at once and covers the 3 hours before the current 3-hour UTC block, plus the block's first minute. Its times are constructed: each measurement counts as received one minute after it was taken. The same scenario, block, run ID, and seed give the same messages.

## Run and check

With the [local services](../../infrastructure/compose/README.md) running, publish a scenario from a container. It needs only Docker; the arguments below work after the scenario name too.

```powershell
docker compose -f infrastructure/compose/compose.yaml run --rm simulator storm
```

Or from the repository root with a virtual environment in `.venv`:

```powershell
.venv\Scripts\python.exe -m pip install -r apps/simulator/requirements.txt
```

```powershell
.venv\Scripts\python.exe -m apps.simulator.src.simulate storm
```

It prints the `run_id` and the forecast block. The forecast follows within about two minutes at `/api/v1/forecasts?run_id=<run_id>`. Read the measurements at `/api/v1/measurements?run_id=<run_id>&end_utc=<block>`; real data is returned without `run_id` and never includes simulations. `--run-id`, `--seed`, `--bootstrap-servers`, and `--stdout` change the defaults. Publishing a run ID again for the same block adds nothing to the database.

Simulated measurements stay in Kafka, the database, and the streaming archive like real ones; the `run_id` tells them apart.

```powershell
.venv\Scripts\python.exe -m unittest apps.simulator.tests.test_simulate
```
