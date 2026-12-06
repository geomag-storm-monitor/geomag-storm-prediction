"""Audit historical data and publish chronological Kp splits."""

import argparse
import hashlib
import json
from bisect import bisect_right
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession, functions as F

from ml.training.build_kp_table import forecast_bounds
from packages.contracts.src.kp import BLOCK, MINUTE_VALUES, SCHEMA_VERSION

SPLITS = ("train", "validation", "test")
EXCLUDED = "excluded"
COVERAGE = tuple(count for _, count in MINUTE_VALUES.values())
EXPECTED_MINUTES = int(BLOCK.total_seconds()) // 60


def parse_plan(config):
    start, end = forecast_bounds(config)
    validation, test = (
        datetime.fromisoformat(config[key]) for key in ("validation_start_utc", "test_start_utc")
    )
    gap = timedelta(hours=config["boundary_gap_hours"])
    if not start < validation < test < end or gap < BLOCK or gap % BLOCK:
        raise ValueError("Invalid split boundaries or embargo")
    exclusions = [
        (boundary - gap, boundary + gap, "split_boundary_gap")
        for boundary in (validation, test)
    ]
    exclusions += [
        (datetime.fromisoformat(item["start_utc"]), datetime.fromisoformat(item["end_utc"]), item["reason"])
        for item in config["exclusions"]
    ]
    for left, right, _ in [(validation, test, ""), *exclusions]:
        if not start <= left < right <= end or any(
            time.utcoffset() != timedelta(0) or (time - start) % BLOCK for time in (left, right)
        ):
            raise ValueError("Split and exclusion times must be UTC block boundaries within the table")
    return start, end, (validation, test), exclusions


def assign_blocks(times, labels, cuts, exclusions):
    """Keep contiguous runs of positive Kp in one split or exclude the whole run."""
    split = [SPLITS[bisect_right(cuts, time)] for time in times]
    reasons = [
        [reason for left, right, reason in exclusions if left <= time < right]
        for time in times
    ]
    episode_starts = []
    for positive, indexes in groupby(range(len(times)), key=lambda index: labels[index] == 1):
        indexes = list(indexes)
        if not positive:
            continue
        first = indexes[0]
        episode_starts.append(first)
        if any(reasons[i] or split[i] != split[first] for i in indexes):
            for i in indexes:
                if not reasons[i]:
                    reasons[i].append("adjacent_positive_episode")
    return [EXCLUDED if reason else name for name, reason in zip(split, reasons)], reasons, episode_starts


def audit(rows, names, episodes):
    annual = defaultdict(dict)
    splits = defaultdict(dict)
    for index, row in enumerate(rows):
        time = datetime.fromtimestamp(row["epoch"], UTC)
        label = row["label_g1_plus"]
        counts = [row[name] for name in COVERAGE]
        for table, key in ((annual, str(time.year)), (splits, names[index])):
            stats = table[key]
            stats["blocks"] = stats.get("blocks", 0) + 1
            for event, condition in (
                ("g1_plus_blocks", label == 1),
                ("missing_labels", label is None),
                ("g1_plus_episode_starts", index in episodes),
                ("no_valid_features", not any(counts)),
                ("all_features_present", all(counts)),
                ("g1_plus_with_no_valid_features", label == 1 and not any(counts)),
            ):
                stats[event] = stats.get(event, 0) + int(condition)
            for field, count in zip(COVERAGE, counts):
                stats[field] = stats.get(field, 0) + count
    for table in (annual, splits):
        for stats in table.values():
            available_labels = stats["blocks"] - stats["missing_labels"]
            stats["g1_plus_share"] = stats["g1_plus_blocks"] / available_labels if available_labels else None
            for field in COVERAGE:
                stats[f"{field}_coverage"] = stats[field] / (stats["blocks"] * EXPECTED_MINUTES)
            stats["all_features_present_share"] = stats["all_features_present"] / stats["blocks"]
    return dict(annual), dict(splits)


def prepare(spark, dataset, config, output):
    start, end, cuts, exclusions = parse_plan(config)
    if output.exists():
        raise FileExistsError(f"Choose a new split output directory: {output}")
    provenance = (dataset / "provenance.json").read_bytes()
    metadata = json.loads(provenance)
    if metadata["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unexpected Kp table schema version")
    table = spark.read.parquet((dataset / "training.parquet").as_uri())
    rows = (table.select(
        F.unix_seconds("forecast_time_utc").alias("epoch"), "label_g1_plus", *COVERAGE
    ).orderBy("epoch").collect())
    times = [datetime.fromtimestamp(row["epoch"], UTC) for row in rows]
    expected = [start + index * BLOCK for index in range((end - start) // BLOCK)]
    if times != expected:
        raise ValueError("The historical table must contain exactly one row for every expected UTC block")
    labels = [row["label_g1_plus"] for row in rows]
    names, reasons, episodes = assign_blocks(times, labels, cuts, exclusions)
    annual, splits = audit(rows, names, set(episodes))
    for name in SPLITS:
        stats = splits.get(name, {})
        if not 0 < (stats.get("g1_plus_share") or 0) < 1:
            raise ValueError(f"{name} must contain both classes")

    assignment = spark.createDataFrame(
        [(row["epoch"], name) for row, name in zip(rows, names)], "epoch LONG, split STRING"
    ).select(F.timestamp_seconds("epoch").alias("forecast_time_utc"), "split")
    included = table.join(assignment, "forecast_time_utc").where(F.col("split") != EXCLUDED)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        result = Path(temp) / "result"
        result.mkdir()
        (included.coalesce(1).write.partitionBy("split").parquet((result / "splits.parquet").as_uri()))
        report = {
            "plan": config,
            "table_provenance_sha256": hashlib.sha256(provenance).hexdigest(),
            "annual": annual,
            "splits": splits,
            "excluded_blocks": [
                {"forecast_time_utc": time.isoformat(), "reasons": reason}
                for time, reason in zip(times, reasons) if reason
            ],
        }
        (result / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        result.rename(output)
    return splits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("data/processed/kp-history"))
    parser.add_argument("--config", type=Path, default=Path("ml/training/kp_history.json"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-evaluation"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    spark = (SparkSession.builder.appName("Prepare Kp evaluation").master("local[2]")
             .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
             .getOrCreate())
    try:
        summary = prepare(spark, args.dataset.resolve(), config, args.output.resolve())
        print(json.dumps(summary, indent=2))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
