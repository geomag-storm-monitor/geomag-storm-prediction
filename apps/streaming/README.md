# Streaming

Keeps a Parquet archive of the measurements in Kafka and publishes a `forecast-v1` message for each 3-hour block to `solarwind.forecasts.v1`. [src/live.py](src/live.py) runs both, as the `streaming` service of the [local Compose configuration](../../infrastructure/compose/README.md).

| File | Content |
|---|---|
| [src/live.py](src/live.py) | The application: starts the archive and publishes each block's forecast |
| [src/archive.py](src/archive.py) | Spark Structured Streaming from `solarwind.measurements.v1` to Parquet |
| [src/forecast.py](src/forecast.py) | Selects the inputs of one 3-hour block, computes the features, and scores them with the model |

The forecast for `[t, t+3h)` uses measurements from `[t−3h, t)` received no later than `t`. A repeated `event_id` counts once with the first receipt. Features come from [packages/features](../../packages/features/src/kp.py), as in training; the model's `feature_version` selects them. For `kp-g1-v4` (`kp-features-v4`) and `kp-g1-v3` (`kp-features-v3`) a block needs at least 60 minutes with Bz, By and speed together and 60 minutes with density and speed together; for `kp-g1-v1` (`kp-features-v2`) enough Bz in the whole window and in its last hour. Otherwise the status is `insufficient_data`.

The forecast of the current block is computed once the archive holds a real measurement received after the block started: Kafka keeps the collector's order, so the inputs are complete. Without one it is computed 15 minutes after the block (or the program) started from what there is, usually as `insufficient_data`. Blocks that ended while the program was stopped are not forecast. A restart publishes the current block again with the same `event_id` and a new `issued_at_utc`, so the reader must keep one row per `event_id`. A failed publication is retried every 15 seconds while archiving goes on.

A simulation run (`run_id` set) is forecast separately and never mixed with real data. Its time axis is constructed, so receipt order cannot show that it is complete. The run is forecast when its newest measurement starts a 3-hour block and its oldest is 3 hours earlier; the [simulator](../simulator/README.md) publishes such runs. The forecast carries the run's `run_id`, `is_simulated: true`, and the source `simulator`. Runs from the last 24 hours are published again after a restart, and a run is not forecast again for the same block while the program runs.

The archive has one folder per measurement day, and Spark keeps the Kafka position in a checkpoint. In Compose both are in the `streaming-data` volume; outside it they default to `data/archive/measurements` and `checkpoints/measurement-archive`, which Git ignores. Delete them only together: a new archive with an old checkpoint lacks the earlier messages, and an old archive with a new checkpoint silently skips new ones. Each batch adds a file and nothing compacts or expires them. Invalid messages are logged and left out, and repeated deliveries stay in the archive. After a stop longer than Kafka's retention, the stream warns and continues without the deleted messages. `KAFKA_BOOTSTRAP_SERVERS`, `ARCHIVE_PATH`, `CHECKPOINT_PATH`, `TRIGGER`, and `MODEL_PATH` change the defaults. Reading and writing Kafka needs the connector `org.apache.spark:spark-sql-kafka-0-10_2.13:4.0.5`; [streaming.Dockerfile](../../infrastructure/docker/streaming.Dockerfile) includes it, the ML image does not.

The model is read from `models/kp-g1-v4/` (#48), which Git does not contain; [build it with the ML flow](../../infrastructure/docker/README.md#kp-g1-v4). `MODEL_PATH=models/kp-g1-v3` or `MODEL_PATH=models/kp-g1-v1` runs an earlier model. `kp-g1-v4` uses the 0.95 percentile instead of the maxima of speed, Ey and pressure, so single SWiPS plasma spikes do not raise its probability. Measurements archived by a collector from before By was added have no By, and a repeated delivery does not replace them, so right after such an upgrade the blocks that contain them can be `insufficient_data` for `kp-g1-v4` and `kp-g1-v3`; this ends 3 hours after the new collector starts. `kp-g1-v3` exceeded the false-alert limit in its 2026 test and did worse with SOLAR1 plasma than with OMNI ([results](../../docs/data/kp-classifier-v3.md)); `kp-g1-v4` has no independent test yet ([results](../../docs/data/kp-classifier-v4.md)). For both, `above_threshold` is shown but no notifications are sent.

## Check

From the repository root. The tests need Spark, so they run in the ML image, and use a small model of their own:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m unittest apps.streaming.tests.test_archive apps.streaming.tests.test_forecast apps.streaming.tests.test_forecast_v3 apps.streaming.tests.test_forecast_v4 apps.streaming.tests.test_live
```
