"""Spark expressions for UTC-aligned Kp model features."""

from pyspark.sql import functions as F

from packages.contracts.src.kp import BLOCK_HOURS, MINUTE_VALUES


def summarize_minutes(measurements):
    """Keep one unambiguous value per field and minute, then aggregate."""
    measurements = measurements.withColumn(
        "minute", F.date_trunc("minute", "measurement_time_utc")
    )
    minutes = measurements.groupBy("minute").agg(
        *[
            aggregate(name).alias(f"{name}_{suffix}")
            for name in MINUTE_VALUES
            for suffix, aggregate in (("min", F.min), ("max", F.max))
        ],
    )
    for name in MINUTE_VALUES:
        low, high = F.col(f"{name}_min"), F.col(f"{name}_max")
        minutes = minutes.withColumn(name, F.when(low == high, low)).withColumn(
            f"{name}_conflict", F.when(low != high, 1).otherwise(0)
        )
    # Each input block produces the forecast at its exclusive end.
    return minutes.groupBy(F.window("minute", f"{BLOCK_HOURS} hours")).agg(
        *[F.avg(name).alias(mean) for name, (mean, _) in MINUTE_VALUES.items()],
        *[F.count(name).alias(count) for name, (_, count) in MINUTE_VALUES.items()],
        *[
            F.sum(f"{name}_conflict").alias(f"{name}_conflicts")
            for name in MINUTE_VALUES
        ],
    ).select(F.col("window.end").alias("forecast_time_utc"), "*").drop("window")
