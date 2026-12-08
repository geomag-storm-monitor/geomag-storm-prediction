# Streaming

Computes a `forecast-v1` message from measurements with the trained model. Reading Kafka, keeping the archive, and publishing forecasts are not implemented yet.

| File | Content |
|---|---|
| [src/forecast.py](src/forecast.py) | Selects the inputs of one 3-hour block, computes the features, and scores them with the model |

The forecast for `[t, t+3h)` uses measurements from `[t−3h, t)` received no later than `t`. A repeated `event_id` counts once with the first receipt. Features come from [packages/features](../../packages/features/src/kp.py), as in training. Without enough recent Bz the status is `insufficient_data`.

The model is read from `models/kp-g1-v1/`, which Git does not contain; [build it with the ML flow](../../infrastructure/docker/README.md).

## Check

From the repository root. The tests need Spark, so they run in the ML image, and use a small model of their own:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m unittest apps.streaming.tests.test_forecast
```
