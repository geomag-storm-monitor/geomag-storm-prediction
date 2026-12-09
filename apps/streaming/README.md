# Streaming

Keeps a Parquet archive of the measurements in Kafka and computes a `forecast-v1` message with the trained model. Publishing forecasts is not implemented yet, and no container runs the stream.

| File | Content |
|---|---|
| [src/archive.py](src/archive.py) | Spark Structured Streaming from `solarwind.measurements.v1` to Parquet |
| [src/forecast.py](src/forecast.py) | Selects the inputs of one 3-hour block, computes the features, and scores them with the model |

The forecast for `[t, t+3h)` uses measurements from `[t−3h, t)` received no later than `t`. A repeated `event_id` counts once with the first receipt. Features come from [packages/features](../../packages/features/src/kp.py), as in training. Without enough recent Bz the status is `insufficient_data`.

The archive has one folder per measurement day and defaults to `data/archive/measurements`; the Kafka position is kept in `checkpoints/measurement-archive`. Git ignores both. Invalid messages are logged and left out, and repeated deliveries stay in the archive. After a stop longer than Kafka's retention, the stream warns and continues without the deleted messages. `KAFKA_BOOTSTRAP_SERVERS`, `ARCHIVE_PATH`, `CHECKPOINT_PATH`, and `TRIGGER` change the defaults. Reading Kafka needs the connector `org.apache.spark:spark-sql-kafka-0-10_2.13:4.0.5`, which the ML image does not include.

The model is read from `models/kp-g1-v1/`, which Git does not contain; [build it with the ML flow](../../infrastructure/docker/README.md).

## Check

From the repository root. The tests need Spark, so they run in the ML image, and the forecast tests use a small model of their own:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m unittest apps.streaming.tests.test_archive apps.streaming.tests.test_forecast
```
