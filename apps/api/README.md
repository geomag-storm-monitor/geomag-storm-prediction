# Backend

Stores measurements and forecasts from Kafka in PostgreSQL and serves them over HTTP.

| File | Content |
|---|---|
| [src/schema.sql](src/schema.sql) | Table definition |
| [src/store.py](src/store.py) | Creates the tables and saves validated `measurement-v1` and `forecast-v1` messages |
| [src/consumer.py](src/consumer.py) | Reads `solarwind.measurements.v1` and `solarwind.forecasts.v1` and saves each message |
| [src/queries.py](src/queries.py) | Reads stored rows back as `measurement-v1` and `forecast-v1` messages |
| [src/app.py](src/app.py) | HTTP API |

A repeated `event_id` is ignored, so the first receipt time is kept.

## HTTP API

`GET /api/v1/measurements`, `GET /api/v1/measurements/latest`, and `GET /api/v1/forecasts` follow the [API responses](../../packages/contracts/api.md). Forecasts are model outputs, not observations or alerts. Status `503` means that PostgreSQL cannot be reached or the consumer has not created the table yet. Each request opens its own database connection. There is no authentication, so it must stay reachable only from this computer.

The [local Compose configuration](../../infrastructure/compose/README.md) runs it as the `api` service on port 8000. To run it outside Docker, first stop that service to free the port, then use a PowerShell window with `PGPASSWORD` set, as below:

```powershell
.venv\Scripts\python.exe -m uvicorn apps.api.src.app:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000/api/v1/measurements/latest>, or <http://127.0.0.1:8000/docs> to try the parameters. Stop it with Ctrl+C.

## Consumer

One consumer reads both topics in the group `measurement-storage`. An offset is committed only after its message was stored or rejected, so a message can be delivered again but is not skipped by a restart. Messages that are not valid for their topic's contract are logged and skipped. Streaming can publish a block's forecast again after a restart; the first one stored is kept. Until the first forecast is published the forecast topic may not exist; the consumer logs a warning, keeps storing measurements, and can take about 5 minutes to notice the new topic. A database failure ends the program: in Compose, Docker restarts it until PostgreSQL is available; outside Docker, start it again. During a Kafka outage it keeps running and continues when the broker returns. Messages that Kafka has deleted after its retention time cannot be read again. After a forced stop, Kafka can take about 45 seconds to hand the topic to the next start.

`KAFKA_BOOTSTRAP_SERVERS`, `PGHOST`, `PGUSER`, `PGDATABASE`, and `PGPASSWORD` configure the connections. All but the password default to the local services. The [local Compose configuration](../../infrastructure/compose/README.md) runs it as the `consumer` service.

## Failure trials

Run by hand on 2026-12-08 against the local Compose services:

| Trial | Result |
|---|---|
| PostgreSQL stopped for about 4 minutes | The consumer restarted repeatedly, then stored the waiting messages; every `event_id` in the topic was in the table |
| Kafka stopped for about 3 minutes | The consumer kept running and continued afterwards; the collector logged delivery errors meanwhile |
| Group reset to the oldest offset, consumer killed midway and started again | It continued from the committed offset, reported only duplicates, and left the stored rows unchanged |
| Unusable messages on a temporary topic and schema | Each was rejected, and the following valid message was stored |

## Run and check

From the repository root, with the [local services](../../infrastructure/compose/README.md) running and a virtual environment in `.venv`:

```powershell
.venv\Scripts\python.exe -m pip install -r apps/api/requirements-test.txt
```

```powershell
$env:PGPASSWORD = ((Get-Content infrastructure/compose/.env | Select-String '^POSTGRES_PASSWORD=').Line -split '=', 2)[1]
```

```powershell
.venv\Scripts\python.exe -m unittest apps.api.tests.test_store apps.api.tests.test_consumer apps.api.tests.test_queries apps.api.tests.test_app
```

Without `PGPASSWORD`, the database tests are skipped. They use a separate schema and leave stored measurements unchanged.

To run the consumer outside Docker, first stop the `consumer` service, because a second member of the group stays idle. Then start it in the same PowerShell window and stop it with Ctrl+C:

```powershell
.venv\Scripts\python.exe -m apps.api.src.consumer
```
