"""Spark expressions for UTC-aligned Kp model features."""

from pyspark.sql import functions as F

from packages.contracts.src.kp import BLOCK_HOURS, MINUTE_VALUES


def unique_minutes(measurements, fields):
    """Keep one unambiguous value per field and minute."""
    measurements = measurements.withColumn(
        "minute", F.date_trunc("minute", "measurement_time_utc")
    )
    minutes = measurements.groupBy("minute").agg(
        *[
            aggregate(name).alias(f"{name}_{suffix}")
            for name in fields
            for suffix, aggregate in (("min", F.min), ("max", F.max))
        ],
    )
    for name in fields:
        low, high = F.col(f"{name}_min"), F.col(f"{name}_max")
        minutes = minutes.withColumn(name, F.when(low == high, low)).withColumn(
            f"{name}_conflict", F.when(low != high, 1).otherwise(0)
        )
    return minutes


def summarize_minutes(measurements):
    minutes = unique_minutes(measurements, MINUTE_VALUES)
    # Each input block produces the forecast at its exclusive end.
    return minutes.groupBy(F.window("minute", f"{BLOCK_HOURS} hours")).agg(
        *[F.avg(name).alias(mean) for name, (mean, _) in MINUTE_VALUES.items()],
        *[F.count(name).alias(count) for name, (_, count) in MINUTE_VALUES.items()],
        *[
            F.sum(f"{name}_conflict").alias(f"{name}_conflicts")
            for name in MINUTE_VALUES
        ],
    ).select(F.col("window.end").alias("forecast_time_utc"), "*").drop("window")


def summarize_bz(measurements):
    """Calculate extra Bz features from [t-3h, t) and [t-60m, t)."""
    bz = F.col("bz_gsm_nt")
    minutes = unique_minutes(measurements, ("bz_gsm_nt",)).withColumn(
        "block", F.window("minute", f"{BLOCK_HOURS} hours")
    )
    recent = F.when(F.col("minute") >= F.col("block.end") - F.expr("INTERVAL 60 MINUTES"), bz)
    return minutes.groupBy("block").agg(
        F.min(bz).alias("bz_min_nt"),
        F.sum((bz < 0).cast("int")).alias("bz_negative_minutes"),
        F.avg(recent).alias("bz_recent_60_mean_nt"),
        F.count(recent).alias("bz_recent_60_minutes"),
        F.count(bz).alias("bz_verified_minutes"),
    ).select(F.col("block.end").alias("forecast_time_utc"), "*").drop("block")
