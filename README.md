# Geomagnetic storm prediction

A project for analyzing solar wind data and forecasting geomagnetic disturbances using a Lambda architecture. The repository currently contains a project structure and agent instructions; the services have not yet been implemented.

- `apps/` — NOAA ingestion, simulator, streaming, API, and dashboard.
- `ml/` — data exploration, model training, and evaluation.
- `packages/` — shared features and data contracts.
- `data/`, `docs/`, `infrastructure/`, `scripts/`, `tests/` — sample data, documentation, environment configuration, and tests.

The planned stack includes Python, PySpark, Spark MLlib, Kafka, Parquet, FastAPI, PostgreSQL, React, TypeScript, and Docker Compose. Integration details and versions remain to be determined.

The model target remains an open decision: the official NOAA G1+ classification is based on Kp, whereas the Dst ≤ −50 nT threshold concerns a different index. These definitions are not equivalent. The forecast horizon and label source also remain to be determined.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the planned components, data flow, and open decisions, and [SECURITY.md](SECURITY.md) for security guidance.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for issue, branch, commit, and pull request conventions. GitHub issue and pull request templates are available in `.github/`.
