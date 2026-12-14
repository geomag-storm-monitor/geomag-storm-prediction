"""Spark expressions for UTC-aligned Kp model features."""

from pyspark.sql import functions as F

import math

from packages.contracts.src.kp import (
    BLOCK_HOURS, COUNTS_V3, COUNTS_V4, COUPLING_MINUTE_VALUES, FEATURES_V3, FEATURES_V4,
    JOINT_COUNTS_V3, JOINT_COUNTS_V4, MINUTE_VALUES, PEAKS_V4, PERCENTILE_V4,
)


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


def coupling_minutes(measurements):
    """One row per minute with Bz, By, speed and density and the minute coupling values.

    Magnetic field and plasma messages of the same minute are joined here. A field whose
    sources disagree in a minute is null in that minute (unique_minutes). A value that needs
    a missing input is null; Spark avoids nulls in avg, max and count.
    """
    minutes = unique_minutes(measurements, COUPLING_MINUTE_VALUES)
    bz, by, v, n = (F.col(name) for name in COUPLING_MINUTE_VALUES)
    half = F.abs(F.sin(F.atan2(by, bz) / 2))
    # Bs = max(0, -Bz) written with when: greatest() would turn a missing Bz into 0.
    bs = F.when(bz >= 0, F.lit(0.0)).otherwise(-bz)
    return minutes.select(
        "minute", bz, by, v, n,
        (v * bs * 1e-3).alias("ey"),
        (F.pow(v, 4 / 3) * F.pow(F.hypot(by, bz), 2 / 3) * F.pow(half, 8 / 3)).alias("newell"),
        (F.lit(1.6726e-6) * n * F.pow(v, 2)).alias("pressure"),
    )


def summarize_coupling(measurements, percentile=None):
    """Measurement features for every 3-hour UTC window with data.

    Without percentile these are the features of kp-features-v3 with the maxima of pressure,
    speed and Ey. With percentile (kp-features-v4: PERCENTILE_V4) the three maxima are
    replaced by the exact percentile of the same minute values, named as in PEAKS_V4.
    The row of the window [t - 3 h, t) has forecast_time_utc = t. A window without any
    measurement has no row; the caller decides what a missing block means.
    """
    def peak(column, name):
        if percentile is None:
            return F.max(column).alias(name)
        # Exact, with linear interpolation; nulls are left out, an empty window gives null.
        return F.percentile(column, F.lit(percentile)).alias(PEAKS_V4[name])

    minutes = coupling_minutes(measurements).withColumn(
        "block", F.window("minute", f"{BLOCK_HOURS} hours")
    )
    recent = F.col("minute") >= F.col("block.end") - F.expr("INTERVAL 60 MINUTES")
    return minutes.groupBy("block").agg(
        F.avg("newell").alias("newell_mean"),
        F.avg(F.when(recent, F.col("newell"))).alias("newell_last60_mean"),
        peak("pressure", "pressure_max_npa"),
        peak("speed_km_s", "speed_max_km_s"),
        peak("ey", "ey_max_mv_m"),
        F.avg("ey").alias("ey_mean_mv_m"),
        F.count("bz_gsm_nt").alias("bz_minutes"),
        F.count("speed_km_s").alias("plasma_minutes"),
        F.count("newell").alias("newell_minutes"),
        F.count("pressure").alias("pressure_minutes"),
    ).select(F.col("block.end").alias("forecast_time_utc"), "*").drop("block")


def add_calendar(frame, column="forecast_time_utc"):
    """Add doy_cos and ut_cos of the forecast time. Needs a Spark session in UTC."""
    zone = frame.sparkSession.conf.get("spark.sql.session.timeZone")
    if zone != "UTC":
        raise ValueError(f"calendar features need spark.sql.session.timeZone UTC, not {zone}")
    time = F.col(column)
    return (frame
            .withColumn("doy_cos", F.cos(2 * math.pi * F.dayofyear(time) / 365.25))
            .withColumn("ut_cos", F.cos(2 * math.pi * F.hour(time) / 24)))


def features_v3(measurements):
    """kp-features-v3 of every window with data: forecast_time_utc, the 8 features, counts."""
    return add_calendar(summarize_coupling(measurements)).select(
        "forecast_time_utc", *FEATURES_V3, *COUNTS_V3, *JOINT_COUNTS_V3
    )


def features_v4(measurements):
    """kp-features-v4 of every window with data: forecast_time_utc, the 8 features, counts."""
    return add_calendar(summarize_coupling(measurements, PERCENTILE_V4)).select(
        "forecast_time_utc", *FEATURES_V4, *COUNTS_V4, *JOINT_COUNTS_V4
    )
