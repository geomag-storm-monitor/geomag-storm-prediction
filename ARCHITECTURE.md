# Architecture

## Purpose and status

The system is intended to analyze solar wind measurements and forecast geomagnetic disturbances using a Lambda architecture: offline batch analysis and model training alongside live stream processing. The offline Spark jobs build the Kp training table from NASA OMNI 1-min and GFZ Kp inputs, compare classifiers on time-ordered folds, and freeze the chosen model. A local Compose configuration runs Kafka, the NOAA collector, PostgreSQL, Spark Structured Streaming that archives measurements and publishes a forecast for each 3-hour block, the consumer that stores measurements and forecasts, and the HTTP API that serves them. The simulator publishes a synthetic scenario on demand. The live forecast uses `kp-g1-v4`, trained on NASA OMNI 1-min data of 1998-2025: `kp-g1-v3` with the 0.95 percentile instead of the plasma maxima, so single SOLAR1 plasma spikes do not raise it. It has no independent test yet. [kp-g1-v4](docs/data/kp-classifier-v4.md) · [kp-g1-v3](docs/data/kp-classifier-v3.md) · [history: kp-g1-v1 on DSCOVR](docs/data/kp-classifier.md)

## Data flow

```text
NOAA SWPC ──> ingestion ──> Kafka ──> Spark Structured Streaming
                  ^                         │
              simulator               features + model
                                            │
                         ┌──────────────────┴─────────────────┐
                         v                                    v
                  Parquet archive                     Kafka results/events
                                                              │
                                                              v
                                                   API + PostgreSQL
                                                              │
                                                              v
                                                         dashboard

Historical data ──> shared features ──> Spark ML training ──> model
```

The exact sink and consumer implementation remains to be designed and verified. Kafka retention and checkpoint configuration affect recovery; the diagram does not imply lossless or exactly-once delivery across the entire pipeline.

## Components

- **Ingestion** (`apps/ingestion`): retrieves NOAA solar wind data, validates and normalizes records, and publishes telemetry to Kafka.
- **Simulator** (`apps/simulator`): a one-shot container (or command) that publishes a repeatable synthetic scenario (`quiet`, `storm`, or `gap`) to the measurement topic using the same data contract. Every message has `is_simulated: true`, the source `simulator`, and a `run_id`. Streaming forecasts each complete run separately from real data, and the API returns it only for that `run_id`. The measurement times of a run are constructed, so it shows that the pipeline works, not how well the model predicts.
- **Streaming** (`apps/streaming`): computes time-based features and runs model inference with Spark Structured Streaming; archives results and publishes events, for real data and for simulation runs.
- **API** (`apps/api`): exposes recent measurements, predictions, and alerts, with PostgreSQL for application-facing history and WebSocket for live updates.
- **Dashboard** (`apps/dashboard`): React and TypeScript interface for time-series data, status, and forecasts. API mode shows real data from the local HTTP API. Simulation mode uses the same endpoints with an explicit run ID and labels the results as simulated. The current forecast and history show joint input coverage from the stored v3 and v4 forecast records. The optional Compose profile serves the built dashboard with Nginx and proxies API requests on the same origin. The offline demo uses shared API v1 examples and simulated scenarios. [Dashboard setup](apps/dashboard/README.md)
- **Machine learning** (`ml`): exploratory analysis, Spark MLlib training, and evaluation using historical data. The standard pipeline runs Spark locally. An [optional Spark Standalone run](infrastructure/docker/README.md#train-v4-on-spark-standalone) fits and evaluates v4 from the existing training table using two worker containers and stores its artifacts separately.
- **Shared packages** (`packages`): data contracts and feature definitions used across components. Shared code alone does not guarantee identical batch and streaming behavior; parity must be tested.
- **Infrastructure** (`infrastructure`): container images, the ML Compose environment, and a [local Compose configuration](infrastructure/compose/README.md) for Kafka, the NOAA collector, PostgreSQL, Spark Structured Streaming, the consumer, the HTTP API, and the optional dashboard.

## Data and reliability principles

Use UTC, explicit units, event provenance, and separate measurement and processing times. Preserve simulation labels throughout the pipeline. Expose missing, delayed, or stale data rather than presenting it as fresh. Design sinks and consumers for retries and duplicates, and document checkpoint and retention behavior. Keep large datasets, generated artifacts, runtime state, and secrets out of Git.

## Message contracts

Kafka topics and the versioned measurement and forecast messages are defined in [packages/contracts](packages/contracts/README.md), together with the [API responses](packages/contracts/api.md) for the dashboard. Alert messages are not defined yet.

## Open decisions

- **Model validation:** verify the historical joins and the availability of real-time inputs before deploying the planned three-hour Kp classifier. The [data plan](docs/data/kp-data-sources.md) defines the G1+ threshold, definitive GFZ labels, and UTC windows.
- **Model and feature design:** validate available data, time windows, missing-data handling, and batch/stream parity before choosing the final pipeline.
- **Operational details:** select compatible dependency versions, retention periods, alert thresholds, and deployment settings during implementation.

