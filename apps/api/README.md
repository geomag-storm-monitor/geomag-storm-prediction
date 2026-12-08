# Backend

Stores measurements from Kafka in PostgreSQL. The API is not implemented yet.

| File | Content |
|---|---|
| [src/schema.sql](src/schema.sql) | Table definition |
| [src/store.py](src/store.py) | Creates the table and saves validated `measurement-v1` messages |
| [src/consumer.py](src/consumer.py) | Reads `solarwind.measurements.v1` and saves each message |

A repeated `event_id` is ignored, so the first receipt time is kept.

## Consumer

The consumer group is `measurement-storage`. An offset is committed only after its message was stored or rejected, so a message can be delivered again but is not skipped by a restart. Messages that are not valid `measurement-v1` are logged and skipped. A database failure ends the program; restart it when PostgreSQL is available. After a forced stop, Kafka can take about 45 seconds to hand the topic to the next start.

`KAFKA_BOOTSTRAP_SERVERS`, `PGHOST`, `PGUSER`, `PGDATABASE`, and `PGPASSWORD` configure the connections. All but the password default to the local services. The [local Compose configuration](../../infrastructure/compose/README.md) runs it as the `consumer` service.

## Run and check

From the repository root, with the [local services](../../infrastructure/compose/README.md) running and a virtual environment in `.venv`:

```powershell
.venv\Scripts\python.exe -m pip install -r apps/api/requirements.txt
```

```powershell
$env:PGPASSWORD = ((Get-Content infrastructure/compose/.env | Select-String '^POSTGRES_PASSWORD=').Line -split '=', 2)[1]
```

```powershell
.venv\Scripts\python.exe -m unittest apps.api.tests.test_store apps.api.tests.test_consumer
```

Without `PGPASSWORD`, the database tests are skipped. They use a separate schema and leave stored measurements unchanged.

To run the consumer outside Docker, first stop the `consumer` service, because a second member of the group stays idle. Then start it in the same PowerShell window and stop it with Ctrl+C:

```powershell
.venv\Scripts\python.exe -m apps.api.src.consumer
```
