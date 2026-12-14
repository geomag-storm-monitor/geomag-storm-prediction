# Local live services

Start Docker Desktop, then run these PowerShell commands from the repository root.

Once, create the local password file and replace `change-me` in it. Git ignores `.env`.

```powershell
Copy-Item infrastructure/compose/.env.example infrastructure/compose/.env
```

Every Compose command for this file needs it. Then start the services:

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait
```

This starts Kafka, PostgreSQL, and, once Kafka is healthy, the [NOAA collector](../../apps/ingestion/README.md), which publishes real measurements to `solarwind.measurements.v1`. The [consumer](../../apps/api/README.md) stores them in PostgreSQL once both are healthy. The `api` service serves the stored measurements and forecasts. The [streaming](../../apps/streaming/README.md) service archives them and publishes a forecast for each 3-hour block to `solarwind.forecasts.v1`, which the consumer stores. The first start builds the collector, backend, and streaming images. The containers start again with Docker Desktop until `stop` or `down`.

## Dashboard

Start the local stack with the optional dashboard profile:

```powershell
docker compose -f infrastructure/compose/compose.yaml --profile dashboard up -d --wait
```

Open [the dashboard](http://127.0.0.1:8080/) and select **API** under **Tryb**. The image builds the dashboard with Node.js and serves the static files with Nginx after the API passes its health check. Compose publishes the dashboard port on loopback. Nginx forwards `/api/` to `api:8000` on the Compose network.

After editing the dashboard, rebuild its image with `docker compose -f infrastructure/compose/compose.yaml --profile dashboard up -d --wait --build dashboard`. For live frontend editing, use the [Vite development server](../../apps/dashboard/README.md#local-development).

## Model

The `streaming` service reads `models/kp-g1-v4/` from this computer; Git does not contain it, so [build it with the ML flow](../docker/README.md#kp-g1-v4) first. To run an earlier model, set `MODEL_PATH=models/kp-g1-v3` or `MODEL_PATH=models/kp-g1-v1` for the service. Without it the service logs `No model in ...` and keeps restarting while the other services work. `up --wait` can still report success, so check its log. To leave it out:

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait kafka ingestion postgres consumer api
```

## Application services

Rebuild after changing the code, because each image holds a copy of it:

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait --build
```

Follow a log, or stop one service. Use `consumer`, `api`, or `streaming` instead of `ingestion` for the others:

```powershell
docker compose -f infrastructure/compose/compose.yaml logs -f ingestion
```

```powershell
docker compose -f infrastructure/compose/compose.yaml stop ingestion
```

To start only the broker, add `kafka` after `up -d --wait`.

`CERTIFICATE_VERIFY_FAILED` during the build or in the log means that something on the computer or network replaces HTTPS certificates, for example antivirus HTTPS scanning, which containers do not trust. Exclude `pypi.org`, `files.pythonhosted.org`, `repo1.maven.org`, and `services.swpc.noaa.gov` from that scanning.

## Simulator

The `simulator` service publishes one [simulated scenario](../../apps/simulator/README.md) and exits, so `up` does not start it, and `up --build` does not rebuild it: after changing the simulator, run `docker compose -f infrastructure/compose/compose.yaml build simulator`. Run it with the scenario name (`quiet`, `storm`, or `gap`); the first run builds its image. It needs the services above and, for the forecast, the model.

```powershell
docker compose -f infrastructure/compose/compose.yaml run --rm simulator storm
```

## HTTP API

Open <http://127.0.0.1:8000/api/v1/measurements/latest> or <http://127.0.0.1:8000/api/v1/forecasts>, or <http://127.0.0.1:8000/docs> to try the parameters. The [paths and responses](../../packages/contracts/api.md) are documented with the contracts. The port is published only on this computer. The service is healthy once it can read the table, which the consumer creates.

## Kafka

The Compose file runs one Apache Kafka 4.3.1 broker and controller in the same container. Connect from Windows at `127.0.0.1:9092` or from another service on the Compose network at `kafka:19092`. The controller port stays inside the Compose network. The listeners use plaintext and are intended for local development.

## Publish and read a test message

```powershell
docker compose -f infrastructure/compose/compose.yaml exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:19092 --create --if-not-exists --topic smoke-test --partitions 1 --replication-factor 1
'kafka-smoke-test' | docker compose -f infrastructure/compose/compose.yaml exec -T kafka /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server kafka:19092 --topic smoke-test
docker compose -f infrastructure/compose/compose.yaml exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:19092 --topic smoke-test --from-beginning --max-messages 1 --timeout-ms 10000
```

The consumer should print `kafka-smoke-test`. Windows PowerShell can add a UTF-8 byte order mark to piped text, which this check tolerates and a JSON parser may not. Do not send JSON messages through this pipe.

## Retention

The Compose file does not set retention, so Kafka's broker default applies: `log.retention.hours=168` (7 days). Kafka deletes whole log segments, so a message can stay longer. Keep longer history outside Kafka. The running broker reports this value, with `log.roll.hours=168` and no size limit.

## PostgreSQL

PostgreSQL 18.7 has the database and user `geomag`. Connect from Windows at `127.0.0.1:5432` or from another service on the Compose network at `postgres:5432`. The `measurements` and `forecasts` tables are defined in [schema.sql](../../apps/api/src/schema.sql); the `consumer` service creates and fills them.

Open an SQL prompt, and leave it with `\q`:

```powershell
docker compose -f infrastructure/compose/compose.yaml exec postgres psql -U geomag -d geomag
```

This connects inside the container, which does not ask for the password. Connections over the network do.

The password is set when the database is first created. Changing `.env` later does not change it.

## Stop

```powershell
docker compose -f infrastructure/compose/compose.yaml down
```

Include `--profile dashboard` before `down` if you enabled the dashboard profile.

The `kafka-data` volume preserves topics and messages, `postgres-data` the database, and `streaming-data` the measurement archive and Spark checkpoint, between starts. Removing a volume deletes its data; `down -v` removes all three.

See the [Apache Kafka single-node example](https://github.com/apache/kafka/blob/4.3.1/docker/examples/docker-compose-files/single-node/plaintext/docker-compose.yml) for the corresponding listener and controller settings.
