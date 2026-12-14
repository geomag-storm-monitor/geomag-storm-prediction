"""Compute one forecast-v1 message from measurements. Kafka is not used here.

The forecast for the block [t, t+3h) uses measurements from [t-3h, t) that were received
no later than t. The features come from the same functions as the training data. Two models
are supported, told apart by the feature_version of their selection.json: kp-g1-v1
(kp-features-v2), kp-g1-v3 (kp-features-v3) and kp-g1-v4 (kp-features-v4, the default since
#48). v3 and v4 differ only in the plasma peaks (maximum or 0.95 percentile); their coverage
rule, inputs and messages are handled the same way.
"""

import json
import math
from datetime import datetime, timezone

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import Window, functions as F
from pyspark.sql.types import (
    BooleanType, DoubleType, LongType, StringType, StructField, StructType, TimestampType,
)

from packages.contracts.src import messages
from packages.contracts.src.kp import BLOCK, FEATURE_VERSION_V3, FEATURE_VERSION_V4, MODEL_FEATURE_VERSION
from packages.features.src.kp import features_v3, features_v4, summarize_bz, summarize_minutes

# Coupling feature versions (#44, #48) and the function that computes each.
COUPLING_FEATURES = {FEATURE_VERSION_V3: features_v3, FEATURE_VERSION_V4: features_v4}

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
    if selection["feature_version"] not in (MODEL_FEATURE_VERSION, *COUPLING_FEATURES):
        raise ValueError(f"The model expects features {selection['feature_version']}")
    if selection["feature_version"] in COUPLING_FEATURES:
        counts, _ = messages.FORECAST_FEATURES[selection["feature_version"]]
        unknown = set(coverage_minimums(selection)) - set(counts)
        if unknown:
            raise ValueError(f"The coverage rule names unknown counts: {sorted(unknown)}")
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


def compute_features(inputs, forecast_time, feature_version=MODEL_FEATURE_VERSION):
    """Return the features of one block as training had them."""
    if feature_version in COUPLING_FEATURES:
        return compute_features_v3(inputs, forecast_time, feature_version)
    return compute_features_v2(inputs)


def compute_features_v3(inputs, forecast_time, feature_version=FEATURE_VERSION_V3):
    """kp-features-v3 or kp-features-v4 of the block starting at forecast_time. Without data the
    counts are 0, the measurement features None and the calendar features those of
    forecast_time, as in the kp-training-v3 and kp-training-v4 tables."""
    rows = COUPLING_FEATURES[feature_version](inputs).drop("forecast_time_utc").collect()  # at most one block
    found = rows[0].asDict() if rows else {}
    counts, values = messages.FORECAST_FEATURES[feature_version]
    features = {name: found.get(name) for name in values}
    features.update({name: int(found.get(name) or 0) for name in counts})
    if not rows:  # Spark gives no row for a window without measurements
        features["doy_cos"] = math.cos(2 * math.pi * forecast_time.timetuple().tm_yday / 365.25)
        features["ut_cos"] = math.cos(2 * math.pi * forecast_time.hour / 24)
    return features


def coverage_minimums(selection):
    """{count: minimum minutes} of a kp-features-v3 or v4 model's coverage rule."""
    return {key.removeprefix("minimum_"): value for key, value in selection["coverage_rule"].items()
            if key.startswith("minimum_")}


def covered(features, selection):
    """Whether the block meets the model's coverage rule."""
    if selection["feature_version"] in COUPLING_FEATURES:
        return all(features[name] >= minimum for name, minimum in coverage_minimums(selection).items())
    policy = selection["validation_policy_metrics"]
    return (features["bz_minutes"] >= policy["minimum_bz_minutes"]
            and features["bz_recent_60_minutes"] >= policy["minimum_recent_bz_minutes"])


def compute_features_v2(inputs):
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


def predict(spark, model, features, ordered_features, feature_version=MODEL_FEATURE_VERSION):
    """Return the model's probability of G1+ for one set of features.

    kp-g1-v1 was trained with whole-number counts, kp-g1-v3 and kp-g1-v4 with every input as a double.
    """
    def kind(name):
        if feature_version == MODEL_FEATURE_VERSION and name in messages.FEATURE_COUNTS:
            return LongType()
        return DoubleType()

    def value(name):
        found = features[name]
        return found if found is None or isinstance(kind(name), LongType) else float(found)

    schema = StructType([StructField(name, kind(name)) for name in ordered_features])
    row = spark.createDataFrame([tuple(value(name) for name in ordered_features)], schema)
    return model.transform(row).select(vector_to_array("probability")[1]).first()[0]


def message_features(features, feature_version):
    if feature_version in COUPLING_FEATURES:
        return dict(features)
    # The message needs a whole number here; the model gets None, as in training.
    return {**features, "bz_negative_minutes": features["bz_negative_minutes"] or 0}


def forecast_message(spark, model, selection, measurements, forecast_time, issued_at, run_id=None):
    """Return the forecast-v1 message for the block starting at forecast_time (aware UTC)."""
    inputs = input_measurements(measurements, forecast_time, run_id).cache()
    try:
        features = compute_features(inputs, forecast_time, selection["feature_version"])
        sources = sorted(row.source for row in inputs.select("source").distinct().collect())
    finally:
        inputs.unpersist()

    threshold = selection["validation_policy_metrics"]["probability_threshold"]
    probability = None
    if covered(features, selection):
        probability = predict(spark, model, features, selection["ordered_features"],
                              selection["feature_version"])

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
        "features": message_features(features, selection["feature_version"]),
        "sources": [messages.SIMULATOR_SOURCE] if run_id else sources,
        "is_simulated": run_id is not None,
        "run_id": run_id,
    }
    messages.validate_forecast(message)
    return message
