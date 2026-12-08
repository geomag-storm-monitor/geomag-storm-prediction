# Backend

Stores measurements in PostgreSQL. The Kafka consumer and the API are not implemented yet.

| File | Content |
|---|---|
| [src/schema.sql](src/schema.sql) | Table definition |
| [src/store.py](src/store.py) | Creates the table and saves validated `measurement-v1` messages |

A repeated `event_id` is ignored, so the first receipt time is kept.

## Check

From the repository root, with the [local services](../../infrastructure/compose/README.md) running and a virtual environment in `.venv`:

```powershell
.venv\Scripts\python.exe -m pip install -r apps/api/requirements.txt
```

```powershell
$env:PGPASSWORD = ((Get-Content infrastructure/compose/.env | Select-String '^POSTGRES_PASSWORD=').Line -split '=', 2)[1]
```

```powershell
.venv\Scripts\python.exe -m unittest apps.api.tests.test_store
```

Without `PGPASSWORD`, the database tests are skipped. They use a separate schema and leave stored measurements unchanged.
