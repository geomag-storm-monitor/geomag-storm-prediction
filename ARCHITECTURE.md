# Architecture

## Purpose and status

The system is intended to analyze solar wind measurements and forecast geomagnetic disturbances using a Lambda architecture: offline batch analysis and model training alongside live stream processing. The repository includes a local Kafka Compose configuration. The application services below are planned.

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
- **Simulator** (`apps/simulator`): produces repeatable, explicitly labeled synthetic scenarios using the same data contract.
- **Streaming** (`apps/streaming`): computes time-based features and runs model inference with Spark Structured Streaming; archives results and publishes events.
- **API** (`apps/api`): exposes recent measurements, predictions, and alerts, with PostgreSQL for application-facing history and WebSocket for live updates.
- **Dashboard** (`apps/dashboard`): React and TypeScript interface for time-series data, status, alerts, and simulation controls.
- **Machine learning** (`ml`): exploratory analysis, Spark MLlib training, and evaluation using historical data.
- **Shared packages** (`packages`): data contracts and feature definitions used across components. Shared code alone does not guarantee identical batch and streaming behavior; parity must be tested.
- **Infrastructure** (`infrastructure`): the [local Compose configuration](infrastructure/compose/README.md) runs one Kafka broker with a persistent volume. Additional services will be added as their integrations are implemented.

## Data and reliability principles

Use UTC, explicit units, event provenance, and separate measurement and processing times. Preserve simulation labels throughout the pipeline. Expose missing, delayed, or stale data rather than presenting it as fresh. Design sinks and consumers for retries and duplicates, and document checkpoint and retention behavior. Keep large datasets, generated artifacts, runtime state, and secrets out of Git.

## Open decisions

- **Target and labels:** NOAA G1+ uses Kp; Dst ≤ −50 nT is a different criterion. The prediction target and label source are not yet selected.
- **Forecast horizon and alignment:** define the horizon and how historical labels align with measurements before training.
- **Model and feature design:** validate available data, time windows, missing-data handling, and batch/stream parity before choosing the final pipeline.
- **Operational details:** select compatible dependency versions, event schemas, retention periods, alert thresholds, and deployment settings during implementation.

Detailed design notes and diagrams belong in `docs/architecture/`.
