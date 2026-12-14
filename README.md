# Geomagnetic storm prediction

A project for analyzing solar wind data and forecasting geomagnetic disturbances using a Lambda architecture. The historical ML flow, the live NOAA collector with a local Kafka broker, Spark streaming that publishes forecasts, storage of measurements and forecasts in PostgreSQL, an HTTP API for both, and a simulator of synthetic scenarios run today; the live dashboard has not yet been implemented.

- `apps/` — NOAA ingestion, simulator, streaming, API, and dashboard.
- `ml/` — data exploration, model training, and evaluation.
- `packages/` — shared features and data contracts.
- `data/`, `docs/`, `infrastructure/` — sample data, documentation, and environment configuration. Tests live next to the code they check (`apps/*/tests`, `ml/tests`, `packages/*/tests`).

The planned stack includes Python, PySpark, Spark MLlib, Kafka, Parquet, FastAPI, PostgreSQL, React, TypeScript, and Docker Compose. Integration details and versions remain to be determined.

The classifier `kp-g1-v4` estimates the probability of G1+ (definitive GFZ Kp ≥ 5−) for the upcoming three-hour UTC block from the solar wind of the preceding three hours. The historical Spark flow builds its training table from NASA OMNI 1-min data and GFZ Kp of 1998–2025 and trains it with Spark MLlib. [Model and results](docs/data/kp-classifier-v4.md) · [Target and label sources](docs/data/kp-data-sources.md)

The [Big Data project requirements](docs/wymagania-projektu.md) map the research hypotheses, development tools, Spark cluster training, and streaming demonstration to the deliverables for assessment.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the planned components, data flow, and open decisions, and [SECURITY.md](SECURITY.md) for security guidance.

## Run

Put the NASA OMNI 1-min and GFZ Kp files of 1998–2025 listed in [data/README.md](data/README.md) in `data/raw/`. With Docker Desktop started, run the historical ML flow and open Jupyter from the repository root. [Details and options](infrastructure/docker/README.md)

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml up --build
```

To open only Jupyter and the executed notebooks, without running the pipeline again, use the command below. Open the `http://127.0.0.1:8888/tree?token=...` address from its log.

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml up --no-deps jupyter
```

Start the local Kafka broker, PostgreSQL, the NOAA collector, the measurement consumer, and the HTTP API. Create the password file first, as described with the [log, test, and stop commands](infrastructure/compose/README.md).

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait
```

Publish a simulated scenario (`quiet`, `storm`, or `gap`) while the services run. Streaming forecasts it, and the result is served by the API under the printed `run_id`. [Details](apps/simulator/README.md)

```powershell
docker compose -f infrastructure/compose/compose.yaml run --rm simulator storm
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for issue, branch, commit, and pull request conventions. GitHub issue and pull request templates are available in `.github/`.
