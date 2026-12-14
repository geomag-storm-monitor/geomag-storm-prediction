"""Compute one forecast-v1 message from measurements. Kafka is not used here.

The forecast for the block [t, t+3h) uses measurements from [t-3h, t) that were received
no later than t. The features come from the same functions as the training data.
"""

import json
from datetime import datetime, timezone

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import Window, functions as F
from pyspark.sql.types import (
    BooleanType, DoubleType, LongType, StringType, StructField, StructType, TimestampType,
)

from packages.contracts.src import messages
from packages.contracts.src.kp import BLOCK, MODEL_FEATURE_VERSION
from packages.features.src.kp import summarize_bz, summarize_minutes

# Every value of a measurement message: Bz and By (mag), speed and density (plasma).
VALUE_COLUMNS = tuple(field for fields in messages.VALUE_FIELDS.values() for field in fields)
# The fields of a measurement message that the forecast needs.
MEASUREMENT_COLUMNS = StructType([
    StructField("event_id", StringType()),
    StructField("measurement_time_utc", TimestampType()),
    StructField("received_at_utc", TimestampType()),
    StructField("source", StringType()),
    StructField("quality", LongType()),
    *[StructField(name, DoubleType()) for name in VALUE_COLUMNS],
    StructField("is_simulated", BooleanType()),
    StructField("run_id", StringType()),
])


def measurement_frame(spark, batch):
    """Turn measurement-v1 messages into a Spark table with those columns."""
    def value(message, field):
        found = message.get(field)  # a message carries only the values of its kind
        if found is None:
            return None
        if field.endswith("_utc"):
            return datetime.strptime(found, messages.TIME_FORMAT).replace(tzinfo=timezone.utc)
        return float(found) if field in VALUE_COLUMNS else found

    rows = [tuple(value(message, field) for field in MEASUREMENT_COLUMNS.names) for message in batch]
    return spark.createDataFrame(rows, MEASUREMENT_COLUMNS)


def load_model(directory):
    """Return the frozen pipeline and its selection record."""
    selection = json.loads((directory / "selection.json").read_text(encoding="utf-8"))
    if selection["feature_version"] != MODEL_FEATURE_VERSION:
        raise ValueError(f"The model expects features {selection['feature_version']}")
    return PipelineModel.load((directory.resolve() / "pipeline").as_uri()), selection


def input_measurements(measurements, forecast_time, run_id=None):
    """Keep the measurements that the forecast for forecast_time may use."""
    deliveries = Window.partitionBy("event_id").orderBy("received_at_utc")
    return (
        measurements
        # Real data (run_id null) and each simulation run are never mixed.
        .where(F.col("run_id").eqNullSafe(F.lit(run_id)))
        .where((F.col("measurement_time_utc") >= F.lit(forecast_time - BLOCK))
               & (F.col("measurement_time_utc") < F.lit(forecast_time))
               & (F.col("received_at_utc") <= F.lit(forecast_time)))
        # A repeated delivery counts once, with what was received first.
        .withColumn("delivery", F.row_number().over(deliveries))
        .where("delivery = 1")
        .drop("delivery")
        .where((F.col("quality") == 0) | (F.col("is_simulated") & F.col("quality").isNull()))
    )


def compute_features(inputs):
    """Return the 10 features of one block as training had them: without data, a count of
    valid minutes is 0 and every other value is None."""
    found = {}
    for summary in (summarize_minutes(inputs), summarize_bz(inputs)):
        for row in summary.drop("forecast_time_utc").collect():  # at most one block
            found.update(row.asDict())
    features = {name: found.get(name) for name in (*messages.FEATURE_VALUES, *messages.FEATURE_COUNTS)}
    for name in ("bz_minutes", "speed_minutes", "density_minutes", "bz_recent_60_minutes"):
        features[name] = features[name] or 0
    return features


def predict(spark, model, features, ordered_features):
    """Return the model's probability of G1+ for one set of features."""
    schema = StructType([
        StructField(name, LongType() if name in messages.FEATURE_COUNTS else DoubleType())
        for name in ordered_features
    ])
    row = spark.createDataFrame([tuple(features[name] for name in ordered_features)], schema)
    return model.transform(row).select(vector_to_array("probability")[1]).first()[0]


def forecast_message(spark, model, selection, measurements, forecast_time, issued_at, run_id=None):
    """Return the forecast-v1 message for the block starting at forecast_time (aware UTC)."""
    inputs = input_measurements(measurements, forecast_time, run_id).cache()
    try:
        features = compute_features(inputs)
        sources = sorted(row.source for row in inputs.select("source").distinct().collect())
    finally:
        inputs.unpersist()

    policy = selection["validation_policy_metrics"]
    threshold = policy["probability_threshold"]
    probability = None
    if (features["bz_minutes"] >= policy["minimum_bz_minutes"]
            and features["bz_recent_60_minutes"] >= policy["minimum_recent_bz_minutes"]):
        probability = predict(spark, model, features, selection["ordered_features"])

    start = forecast_time.strftime(messages.TIME_FORMAT)
    message = {
        "schema_version": messages.FORECAST_VERSION,
        "event_id": messages.forecast_event_id(selection["model_version"], start, run_id),
        "forecast_time_utc": start,
        "target_end_utc": (forecast_time + BLOCK).strftime(messages.TIME_FORMAT),
        "issued_at_utc": issued_at.strftime(messages.TIME_FORMAT),
        "status": "insufficient_data" if probability is None else "forecast",
        "probability_g1_plus": probability,
        "threshold": threshold,
        "above_threshold": None if probability is None else probability >= threshold,
        "model_version": selection["model_version"],
        "feature_version": selection["feature_version"],
        # The message needs a whole number here; the model gets None, as in training.
        "features": {**features, "bz_negative_minutes": features["bz_negative_minutes"] or 0},
        "sources": [messages.SIMULATOR_SOURCE] if run_id else sources,
        "is_simulated": run_id is not None,
        "run_id": run_id,
    }
    messages.validate_forecast(message)
    return message
