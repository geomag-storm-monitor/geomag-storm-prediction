"""Build a historical, measurement-time-aligned Kp training table with Spark."""

import argparse
import gzip
import json
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession, functions as F

from ml.training.kp_sources import read_dscovr, read_gfz_wdc, source_file
from packages.contracts.src.kp import (
    BLOCK, BLOCK_HOURS, G1_KP_THIRDS, LABEL_SCHEMA, MEASUREMENT_SCHEMA,
    MINUTE_VALUES, SCHEMA_VERSION, TRAINING_COLUMNS,
)
from packages.features.src.kp import summarize_minutes


def forecast_bounds(manifest):
    start, end = (
        datetime.fromisoformat(manifest[key])
        for key in ("forecast_start_utc", "forecast_end_utc")
    )
    for boundary in (start, end):
        if boundary.utcoffset() != UTC.utcoffset(None) or boundary.timestamp() % BLOCK.total_seconds():
            raise ValueError("Bounds must be UTC and aligned to three-hour blocks")
    if start >= end:
        raise ValueError("Forecast end must follow forecast start")
    return start, end


def write_json_lines(stream, records):
    for record in records:
        stream.write(json.dumps(record, allow_nan=False) + "\n")


def extract_inputs(manifest, cache, work, start, end):
    provenance = []
    # Keep one byte per expected minute instead of retaining millions of ISO strings.
    minutes = int((end - start).total_seconds()) // 60
    seen_minutes = {"m1m": bytearray(minutes), "f1m": bytearray(minutes)}
    duplicates = {"m1m": 0, "f1m": 0}
    measurement_start = start - BLOCK
    cache.mkdir(parents=True, exist_ok=True)
    measurements_dir = work / "measurements"
    measurements_dir.mkdir()
    with (work / "labels.jsonl").open("w", encoding="utf-8") as labels:
        for i, batch in enumerate(batched(manifest["inputs"], 100)):
            part = measurements_dir / f"part-{i:04d}.jsonl.gz"
            with gzip.open(part, "wt", encoding="utf-8", compresslevel=1) as measurements:
                for entry in batch:
                    path = source_file(entry, cache)
                    product = entry["product"]
                    if product == "kp_def":
                        records, metadata = read_gfz_wdc(path, start, end)
                        write_json_lines(labels, records)
                    else:
                        records, metadata = read_dscovr(path, product, measurement_start, end - BLOCK)
                        write_json_lines(measurements, records)
                        seen = seen_minutes[product]
                        for record in records:
                            when = datetime.fromisoformat(record["measurement_time_utc"])
                            minute = int((when - measurement_start).total_seconds()) // 60
                            duplicates[product] += seen[minute]
                            seen[minute] = 1
                    stat = path.stat()
                    provenance.append({
                        **entry, **metadata, "filename": path.name, "bytes": stat.st_size,
                        "cached_at_utc": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
                    })
            if (i + 1) % 10 == 0:
                print(f"Extracted {len(provenance)} input files", flush=True)
    return provenance, duplicates


def assemble_table(spark, measurements, labels, start, end):
    seconds = int(BLOCK.total_seconds())
    timeline = spark.range(int(start.timestamp()), int(end.timestamp()), seconds).select(
        F.timestamp_seconds("id").alias("forecast_time_utc")
    )
    interval = F.expr(f"INTERVAL {BLOCK_HOURS} HOURS")
    coverage_columns = [count for _, count in MINUTE_VALUES.values()]
    audit_columns = [f"{name}_conflicts" for name in MINUTE_VALUES]
    invalid_labels = labels.groupBy("forecast_time_utc").agg(
        F.count("*").alias("records")
    ).where("forecast_time_utc IS NULL OR records > 1")
    if invalid_labels.take(1):
        raise ValueError("Each GFZ block must have at most one label record")
    return (
        timeline.join(summarize_minutes(measurements), "forecast_time_utc", "left")
        .join(labels, "forecast_time_utc", "left")
        .fillna(0, subset=coverage_columns + audit_columns)
        .withColumn("input_start_utc", F.col("forecast_time_utc") - interval)
        .withColumn("target_end_utc", F.col("forecast_time_utc") + interval)
        .withColumn("label_g1_plus", (F.col("kp_thirds") >= G1_KP_THIRDS).cast("int"))
        .withColumn("wind_source", F.lit("NOAA NCEI DSCOVR m1m/f1m"))
        .withColumn("kp_source", F.lit("GFZ definitive Kp (10.5880/Kp.0001)"))
        .withColumn("availability_basis", F.lit("measurement_time"))
        .withColumn("is_simulated", F.lit(False))
    )


def quality_summary(table):
    return table.agg(
        F.count("*").alias("blocks"),
        F.count_if(F.col("label_g1_plus") == 0).alias("class_0"),
        F.count_if(F.col("label_g1_plus") == 1).alias("class_1"),
        F.count_if(F.col("label_g1_plus").isNull()).alias("missing_labels"),
        *[
            aggregate(count).alias(f"{count}_{suffix}")
                for _, count in MINUTE_VALUES.values()
            for suffix, aggregate in (("min", F.min), ("total", F.sum))
        ],
        *[
            F.sum(f"{name}_conflicts").alias(f"{name}_conflicts")
            for name in MINUTE_VALUES
        ],
    ).first().asDict()


def build(spark, manifest, cache, output):
    start, end = forecast_bounds(manifest)
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}. Pass a new --output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        inputs, duplicates = extract_inputs(manifest, cache, work, start, end)
        measurements = spark.read.schema(MEASUREMENT_SCHEMA).json(
            (work / "measurements").as_uri()
        )
        labels = spark.read.schema(LABEL_SCHEMA).json((work / "labels.jsonl").as_uri())
        table = assemble_table(spark, measurements, labels, start, end).cache()
        try:
            summary = quality_summary(table)
            destination = work / "result"
            destination.mkdir()
            output_table = table.select(*TRAINING_COLUMNS)
            output_table.write.parquet((destination / "training.parquet").as_uri())
            report = {
                "schema_version": SCHEMA_VERSION,
                "spark_version": spark.version,
                "forecast_start_utc": start.isoformat(),
                "forecast_end_exclusive_utc": end.isoformat(),
                "measurement_start_utc": (start - BLOCK).isoformat(),
                "measurement_end_exclusive_utc": (end - BLOCK).isoformat(),
                "duplicate_minutes_by_product": duplicates,
                "quality": summary,
                "inputs": inputs,
            }
            (destination / "provenance.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
            destination.rename(output)
        finally:
            table.unpersist()
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("kp_may_2024.json"))
    parser.add_argument("--cache", type=Path, default=Path("data/raw/kp-may-2024"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-may-2024"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    spark = (
        SparkSession.builder.appName("Build Kp training table").master("local[2]")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    try:
        result = build(spark, manifest, args.cache.resolve(), args.output.resolve())
        print(json.dumps(result, indent=2))
        print(f"Output: {args.output.resolve()}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
