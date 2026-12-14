"""Build the kp-training-v3 table: kp-features-v3 from OMNI 1-min history and GFZ Kp labels.

With --feature-version kp-features-v4 it builds kp-training-v4 (#48) the same way: the same
minutes, labels and blocks, with the 0.95 percentile instead of the maxima of pressure, speed
and Ey (packages/contracts/src/kp.py).

One row per forecast time t on the 3-hour UTC grid. The features come from the OMNI minutes
of [t - 3 h, t) at L1 measurement time (ml/training/omni_sources.py) and are computed by the
same Spark functions as the live forecast (packages/features/src/kp.py). The label is GFZ
definitive Kp of [t, t + 3 h): G1+ when Kp >= 5- (14 thirds).

Every block of the period has a row. A block without measurements keeps its calendar
features, zero minute counts and null measurement features; the model plan decides which
blocks are usable. Blocks whose label starts in 2026 are refused: January-October 2026 is the
untouched test period of #44.

Spark computes the features one year at a time from minutes passed from pandas, and the
result is written with pyarrow. Spark never touches files here, so the script also runs on
Windows without Hadoop's winutils.exe.
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ml.training.kp_sources import read_gfz_wdc
from ml.training.omni_sources import epoch_minute, load_minutes
from packages.contracts.src.kp import (
    BLOCK, BLOCK_HOURS, COUNTS_V3, COUPLING_MINUTE_VALUES, FEATURE_VERSION_V3, FEATURE_VERSION_V4,
    G1_KP_THIRDS, JOINT_COUNTS_V3, PERCENTILE_V4, TRAINING_COLUMNS_V3, TRAINING_COLUMNS_V4,
    TRAINING_SCHEMA_V3, TRAINING_SCHEMA_V4,
)
from packages.features.src.kp import add_calendar, summarize_coupling

TEST_START = datetime(2026, 1, 1, tzinfo=UTC)
SHIFT_METHOD = "trailing"  # amendment of 2026-12-14 in kp_model_plan_v3.json
MINIMUM_MINUTES = 60  # the coverage rule of kp-g1-v3, reported here, applied by the plan
WIND_SOURCE = "NASA OMNI HRO 1-min, L1 time (trailing 61-min median bow-shock shift removed)"
KP_SOURCE = "GFZ definitive Kp (10.5880/Kp.0001)"
# feature version -> (table schema, table columns, percentile of the peaks or None for maxima)
VERSIONS = {
    FEATURE_VERSION_V3: (TRAINING_SCHEMA_V3, TRAINING_COLUMNS_V3, None),
    FEATURE_VERSION_V4: (TRAINING_SCHEMA_V4, TRAINING_COLUMNS_V4, PERCENTILE_V4),
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def forecast_period(first_year, last_year):
    """Forecast times t in (1 Jan first_year 00:00, 1 Jan last_year+1 00:00), as in #45.

    The first block of a year needs the last three hours of the year before; the block at
    1 Jan 00:00 of first_year would have no inputs in the cache period and is left out.
    """
    start = datetime(first_year, 1, 1, tzinfo=UTC) + BLOCK
    end = datetime(last_year + 1, 1, 1, tzinfo=UTC)
    if end > TEST_START:
        raise ValueError("Forecast times from 2026 on belong to the #44 test period")
    return start, end


def year_features(spark, cache_dir, year, percentile=None):
    """kp-features-v3 measurement features of the windows inside one UTC year, as pandas.

    3-hour windows never cross a year boundary, so the minutes of year Y give the forecast
    times (1 Jan Y 00:00, 1 Jan Y+1 00:00]. Minutes without any value are left out; NaN in
    the cache becomes null. Returns the frame and the number of minutes passed to Spark.
    """
    a, b = datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
    return minute_features(spark, epoch_minute(a), load_minutes(cache_dir, a, b, COUPLING_MINUTE_VALUES),
                           percentile)


def minute_features(spark, first_minute, data, percentile=None):
    """kp-features-v3 measurement features of minute arrays starting at epoch minute first_minute.

    data maps COUPLING_MINUTE_VALUES to equal-length arrays with NaN for a missing value. Used
    for the OMNI cache and for other sources on the same minute grid (the 2026 test). With
    percentile (kp-features-v4) the maxima become that percentile (summarize_coupling).
    """
    import pandas as pd
    from pyspark.sql import functions as F

    values = {name: np.asarray(data[name], dtype=float) for name in COUPLING_MINUTE_VALUES}
    size = len(values[COUPLING_MINUTE_VALUES[0]])
    keep = np.any([np.isfinite(x) for x in values.values()], axis=0)
    minutes = pd.DataFrame({
        "epoch_minute": np.arange(first_minute, first_minute + size, dtype=np.int64)[keep],
        **{name: x[keep] for name, x in values.items()},
    })
    measurements = spark.createDataFrame(minutes).select(
        F.timestamp_seconds(F.col("epoch_minute") * 60).alias("measurement_time_utc"),
        *[F.when(~F.isnan(name), F.col(name)).alias(name) for name in COUPLING_MINUTE_VALUES])
    found = summarize_coupling(measurements, percentile)
    # Times as epoch seconds: PySpark would return them in local time.
    columns = [F.unix_timestamp("forecast_time_utc").alias("forecast_seconds"),
               *[name for name in found.columns if name != "forecast_time_utc"]]
    return found.select(*columns).toPandas(), len(minutes)


def measurement_features(spark, cache_dir, first_year, last_year, percentile=None):
    """Measurement features of all years as a Spark frame keyed by forecast_time_utc."""
    import pandas as pd

    parts, minute_rows = [], 0
    for year in range(first_year, last_year + 1):
        part, rows = year_features(spark, cache_dir, year, percentile)
        parts.append(part)
        minute_rows += rows
        print(f"{year}: {rows} minutes, {len(part)} windows", flush=True)
    return spark_features(spark, pd.concat(parts, ignore_index=True)), minute_rows


def spark_features(spark, frame):
    """The pandas frame of minute_features as a Spark frame keyed by forecast_time_utc."""
    from pyspark.sql import functions as F

    return spark.createDataFrame(frame).select(
        F.timestamp_seconds("forecast_seconds").alias("forecast_time_utc"),
        *[F.when(~F.isnan(name), F.col(name)).alias(name) if frame[name].dtype.kind == "f" else name
          for name in frame.columns if name != "forecast_seconds"])


def read_labels(kp_dir, start, end):
    """GFZ Kp thirds of the blocks [t, t + 3 h) for t in [start, end), and file checksums."""
    labels, files = [], {}
    for year in range(start.year, (end - timedelta(seconds=1)).year + 1):
        path = kp_dir / f"Kp_def{year}.wdc"
        records, _ = read_gfz_wdc(path, start, end)
        labels += [(datetime.fromisoformat(r["forecast_time_utc"]), r["kp_thirds"]) for r in records]
        files[path.name] = sha256(path)
    return labels, files


def assemble(spark, features, labels, start, end, feature_version=FEATURE_VERSION_V3):
    """The training table as a Spark frame, one row per forecast time in [start, end).

    features holds forecast_time_utc and the measurement features of summarize_coupling.
    """
    from pyspark.sql import functions as F

    step = int(BLOCK.total_seconds())
    timeline = spark.range(int(start.timestamp()), int(end.timestamp()), step).select(
        F.timestamp_seconds("id").alias("forecast_time_utc"))
    interval = F.expr(f"INTERVAL {BLOCK_HOURS} HOURS")
    table = (
        timeline.join(features, "forecast_time_utc", "left")
        .join(labels, "forecast_time_utc", "left")
        .fillna(0, subset=[*COUNTS_V3, *JOINT_COUNTS_V3])
        .withColumn("input_start_utc", F.col("forecast_time_utc") - interval)
        .withColumn("target_end_utc", F.col("forecast_time_utc") + interval)
        .withColumn("label_g1_plus", (F.col("kp_thirds") >= G1_KP_THIRDS).cast("int"))
        .withColumn("feature_version", F.lit(feature_version))
        .withColumn("wind_source", F.lit(WIND_SOURCE))
        .withColumn("kp_source", F.lit(KP_SOURCE))
        .withColumn("is_simulated", F.lit(False))
    )
    return add_calendar(table).select(*VERSIONS[feature_version][1])


def to_pandas(table, columns=TRAINING_COLUMNS_V3):
    """Collect the table with times as UTC-aware pandas timestamps, oldest first.

    The times are taken as epoch seconds because PySpark returns timestamps in local time.
    """
    import pandas as pd
    from pyspark.sql import functions as F

    times = ("forecast_time_utc", "input_start_utc", "target_end_utc")
    frame = table.select(
        *[F.unix_timestamp(name).alias(name) if name in times else name for name in columns]
    ).toPandas()
    for name in times:
        frame[name] = pd.to_datetime(frame[name], unit="s", utc=True)
    frame["kp_thirds"] = frame["kp_thirds"].astype("Int64")
    frame["label_g1_plus"] = frame["label_g1_plus"].astype("Int64")
    return frame.sort_values("forecast_time_utc").reset_index(drop=True)


def summary(frame):
    covered = (frame["bz_minutes"] >= MINIMUM_MINUTES) & (frame["plasma_minutes"] >= MINIMUM_MINUTES)
    joint = (frame["newell_minutes"] >= MINIMUM_MINUTES) & (frame["pressure_minutes"] >= MINIMUM_MINUTES)
    labelled = frame["label_g1_plus"].notna()
    return {
        "rows": len(frame),
        "first_forecast_utc": frame["forecast_time_utc"].min().isoformat(),
        "last_forecast_utc": frame["forecast_time_utc"].max().isoformat(),
        "missing_labels": int((~labelled).sum()),
        "g1_plus_rows": int(frame["label_g1_plus"].sum()),
        "rows_without_measurements": int(((frame["bz_minutes"] == 0) & (frame["plasma_minutes"] == 0)).sum()),
        f"rows_with_{MINIMUM_MINUTES}_bz_and_plasma_minutes": int(covered.sum()),
        f"g1_plus_rows_with_{MINIMUM_MINUTES}_bz_and_plasma_minutes": int((covered & (frame["label_g1_plus"] == 1)).sum()),
        f"rows_with_{MINIMUM_MINUTES}_newell_and_pressure_minutes": int(joint.sum()),
        f"g1_plus_rows_with_{MINIMUM_MINUTES}_newell_and_pressure_minutes": int((joint & (frame["label_g1_plus"] == 1)).sum()),
        "rows_with_bz_but_no_newell": int(((frame["bz_minutes"] > 0) & frame["newell_mean"].isna()
                                           & (frame["plasma_minutes"] > 0)).sum()),
    }


def check_cache(cache_dir):
    """The cache provenance; refuses a cache with another shift method or with 2026."""
    provenance = json.loads((cache_dir / "provenance.json").read_text(encoding="utf-8"))
    method = provenance.get("shift_method", "centered")
    if method != SHIFT_METHOD:
        raise ValueError(f"{cache_dir} uses the {method} shift; kp-training-v3 needs {SHIFT_METHOD}. "
                         "Rebuild it with python -m ml.training.omni_sources")
    if provenance.get("includes_test_period"):
        raise ValueError(f"{cache_dir} contains the 2026 test period")
    return provenance


def build(spark, cache_dir, kp_dir, output, first_year, last_year, feature_version=FEATURE_VERSION_V3):
    schema, columns, percentile = VERSIONS[feature_version]
    start, end = forecast_period(first_year, last_year)
    cache_provenance = check_cache(cache_dir)
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}. Pass a new --output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        features, minute_rows = measurement_features(spark, cache_dir, first_year, last_year, percentile)
        label_rows, kp_files = read_labels(kp_dir, start, end)
        labels = spark.createDataFrame(label_rows, "forecast_time_utc TIMESTAMP, kp_thirds INT")
        frame = to_pandas(assemble(spark, features, labels, start, end, feature_version), columns)
        if frame["forecast_time_utc"].max() >= TEST_START:
            raise AssertionError("A forecast time of the test period reached the table")
        result = work / "result"
        result.mkdir()
        frame.to_parquet(result / "training.parquet", index=False)
        report = {
            "schema_version": schema,
            "feature_version": feature_version,
            "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "spark_version": spark.version,
            "forecast_start_utc": start.isoformat(),
            "forecast_end_exclusive_utc": end.isoformat(),
            "input_minutes": minute_rows,
            "label": "GFZ definitive Kp of [t, t + 3 h) >= 14 thirds (5-)",
            "wind_source": WIND_SOURCE,
            "kp_source": KP_SOURCE,
            "quality": summary(frame),
            "inputs": {
                "omni_1min_cache": {
                    "time_basis": cache_provenance["time_basis"],
                    "shift_method": cache_provenance["shift_method"],
                    "files": {name: digest for name, digest in cache_provenance["files"].items()
                              if first_year - 1 <= int(name[8:12]) <= last_year},
                    "cache_files": {path.name: sha256(path) for path in sorted(cache_dir.glob("omni_1min_*.npz"))
                                    if first_year - 1 <= int(path.stem[-4:]) <= last_year},
                },
                "gfz_kp": kp_files,
            },
            "notes": [
                "Features are computed by packages/features/src/kp.py, the same code as the live forecast.",
                "A block without measurements keeps zero counts and null measurement features.",
                f"The coverage rule of kp-g1-v3 and kp-g1-v4 ({MINIMUM_MINUTES} joint minutes for Newell and for pressure, "
                "as amended on 2026-12-14) is not applied here; the quality summary only counts the rows that meet it.",
            ],
        }
        (result / "provenance.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        result.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, default=Path("data/processed/omni-1min"))
    parser.add_argument("--kp", type=Path, default=Path("data/raw/kp-gfz"))
    parser.add_argument("--output", type=Path, default=None,
                        help="default: data/processed/kp-table-v3 or kp-table-v4")
    parser.add_argument("--feature-version", choices=sorted(VERSIONS), default=FEATURE_VERSION_V3)
    parser.add_argument("--first-year", type=int, default=1998)
    parser.add_argument("--last-year", type=int, default=2025)
    args = parser.parse_args()
    args.output = args.output or Path(f"data/processed/kp-table-{args.feature_version.removeprefix('kp-features-')}")
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.appName(f"Build {VERSIONS[args.feature_version][0]} table").master("local[2]")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "8")
             .config("spark.driver.memory", "4g")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .config("spark.ui.enabled", "false")
             .getOrCreate())
    try:
        report = build(spark, args.cache.resolve(), args.kp.resolve(), args.output.resolve(),
                       args.first_year, args.last_year, args.feature_version)
        print(json.dumps(report["quality"], indent=2))
        print(f"Output: {args.output.resolve()}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
