# Local Kafka and collector

Start Docker Desktop, then run these PowerShell commands from the repository root.

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait
```

This starts Kafka and then the [NOAA collector](../../apps/ingestion/README.md), which publishes real measurements to `solarwind.measurements.v1`. The first start builds the collector image. Both containers start again with Docker Desktop until `stop` or `down`.

## Collector

Rebuild after changing the code, because the image holds a copy of it:

```powershell
docker compose -f infrastructure/compose/compose.yaml up -d --wait --build
```

Follow its log, or stop only the collector:

```powershell
docker compose -f infrastructure/compose/compose.yaml logs -f ingestion
```

```powershell
docker compose -f infrastructure/compose/compose.yaml stop ingestion
```

To start only the broker, add `kafka` after `up -d --wait`.

`CERTIFICATE_VERIFY_FAILED` during the build or in the log means that something on the computer or network replaces HTTPS certificates, for example antivirus HTTPS scanning, which containers do not trust. Exclude `pypi.org`, `files.pythonhosted.org`, and `services.swpc.noaa.gov` from that scanning.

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

## Stop

```powershell
docker compose -f infrastructure/compose/compose.yaml down
```

The `kafka-data` volume preserves topics and messages between starts. Removing the volume deletes the broker's stored data.

See the [Apache Kafka single-node example](https://github.com/apache/kafka/blob/4.3.1/docker/examples/docker-compose-files/single-node/plaintext/docker-compose.yml) for the corresponding listener and controller settings.
