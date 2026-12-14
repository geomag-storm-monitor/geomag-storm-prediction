# Ingestion

Polls the NOAA SWPC real-time solar wind files, turns active records into [`measurement-v1`](../../packages/contracts/README.md) messages, and publishes them to the Kafka topic `solarwind.measurements.v1`, keyed by `event_id`.

| File | Content |
|---|---|
| [src/noaa.py](src/noaa.py) | Download and conversion of NOAA records |
| [src/collector.py](src/collector.py) | Polling loop |
| [src/kafka_publisher.py](src/kafka_publisher.py) | Kafka producer that waits for each confirmation |

## Run in Docker

From the repository root, with Docker Desktop started:

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait --build
```

The container connects to `kafka:19092` and runs the [image](../../infrastructure/docker/ingestion.Dockerfile) as a non-root user. [Log and stop commands](../../infrastructure/compose/README.md)

## Run without Docker

From the repository root, with the local Kafka broker running. Stop the `ingestion` container first, or both collectors publish the same measurements.

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r apps/ingestion/requirements.txt
```

```powershell
.venv\Scripts\python.exe -m apps.ingestion.src.collector
```

It polls every 60 seconds until stopped with Ctrl+C. `--once` polls once. `--stdout` prints the messages instead and needs neither Kafka nor the library. Logs go to standard error.

The Kafka address is `127.0.0.1:9092`, changed with `KAFKA_BOOTSTRAP_SERVERS` or `--bootstrap-servers`. `--help` lists the URL, interval, timeout, attempt, delivery, and staleness options.

## Behaviour

- Magnetic field (`mag`) and plasma (`plasma`) are separate messages and are not joined here.
- A measurement is published once per process, with its first receipt time. Later corrections from NOAA are ignored.
- The published identifiers are held in memory. After a restart the whole file, about one day, is published again with a new `received_at_utc`, so consumers keep the first row per `event_id`.
- A failed download is logged and repeated up to `--attempts` times per poll. The other file is still processed.
- A message counts as published only after Kafka confirms it within `--delivery-timeout` seconds. A failure stops that file for the poll; the unsent messages are tried again in the next one. A late delivery can then appear twice with the same `event_id`.
- Malformed records are counted in the log. Missing values stay `null`. A record without the `by_gsm` field is not malformed: its By is sent as `null`, its Bz is kept, and a warning counts such records per poll. A warning reports data older than `--stale-after` minutes.

## Check

```powershell
py -3.12 -m unittest apps.ingestion.tests.test_noaa apps.ingestion.tests.test_collector apps.ingestion.tests.test_kafka_publisher
```
