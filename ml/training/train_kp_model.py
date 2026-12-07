"""Use expanding validation folds to select and freeze a Spark ML classifier."""

import argparse
import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from pyspark.ml import Pipeline
from pyspark.ml.classification import GBTClassifier, LogisticRegression
from pyspark.ml.feature import Imputer, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession, functions as F

from ml.evaluation.kp_metrics import (
    alert_metrics, average_precision, episode_starts, meets_acceptance, probability_metrics,
)
from packages.contracts.src.kp import BZ_FEATURES, MINUTE_VALUES, MODEL_FEATURE_VERSION, SCHEMA_VERSION

LABEL = "label_g1_plus"
BASE_FIELDS = tuple(field for pair in MINUTE_VALUES.values() for field in pair)
FEATURE_SETS = {
    "base": BASE_FIELDS,
    "min": BASE_FIELDS + BZ_FEATURES[:1],
    "negative": BASE_FIELDS + BZ_FEATURES[1:2],
    "recent": BASE_FIELDS + BZ_FEATURES[2:],
    "full": BASE_FIELDS + BZ_FEATURES,
}
CANDIDATES = [
    {"family": "lr", "features": features, "regParam": reg}
    for features in FEATURE_SETS
    for reg in ((0.0, 0.01, 0.1) if features in ("base", "full") else (0.01,))
] + [
    {"family": "gbt", "features": features, "maxDepth": depth, "maxIter": iterations}
    for features, depth, iterations in (("base", 2, 12), ("full", 2, 12), ("full", 3, 24))
]


def spark_session(name):
    return (SparkSession.builder.appName(name).config("spark.sql.session.timeZone", "UTC")
            .config("spark.sql.shuffle.partitions", "4").config("spark.ui.enabled", "false")
            .getOrCreate())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def data_inputs(splits, bz_data):
    metadata = json.loads((bz_data / "metadata.json").read_text(encoding="utf-8"))
    if metadata["version"] != MODEL_FEATURE_VERSION:
        raise ValueError("Unexpected Bz feature version")
    return {
        "split_audit_sha256": digest(splits / "audit.json"),
        "bz_metadata_sha256": digest(bz_data / "metadata.json"),
    }


def read_split(spark, splits, bz_data, name):
    table = spark.read.parquet((splits / "splits.parquet").as_uri() + f"/split={name}")
    extra = spark.read.parquet((bz_data / "features.parquet").as_uri())
    joined = table.join(extra, "forecast_time_utc", "left").fillna(
        0, subset=["bz_verified_minutes", "bz_recent_60_minutes"]
    )
    if joined.where(F.col("bz_minutes") != F.col("bz_verified_minutes")).take(1):
        raise ValueError(f"Bz history differs from the training table in {name}")
    return joined.withColumn("epoch", F.unix_seconds("forecast_time_utc"))


def scoreable(recent_minimum):
    return (F.col("bz_minutes") >= 1) & (F.col("bz_recent_60_minutes") >= recent_minimum)


def classifier(candidate):
    if candidate["family"] == "lr":
        return LogisticRegression(labelCol=LABEL, maxIter=50, regParam=candidate["regParam"])
    return GBTClassifier(labelCol=LABEL, seed=2, minInstancesPerNode=8,
                         maxDepth=candidate["maxDepth"], maxIter=candidate["maxIter"])


def fit(frame, candidate):
    columns = FEATURE_SETS[candidate["features"]]
    filled = [f"filled_{name}" for name in columns]
    return Pipeline(stages=[
        Imputer(strategy="median", inputCols=list(columns), outputCols=filled),
        VectorAssembler(inputCols=filled, outputCol="features"),
        classifier(candidate),
    ]).fit(frame)


def probabilities(model, frame):
    return model.transform(frame).select("epoch", vector_to_array("probability")[1].alias("p"))


def scoring_rows(scored):
    rows = scored.select("epoch", LABEL, "bz_minutes", "bz_recent_60_minutes", "p").orderBy("epoch").collect()
    return (
        np.array([row.epoch for row in rows]), np.array([row[LABEL] for row in rows], dtype=int),
        np.array([row.bz_minutes for row in rows]), np.array([row.bz_recent_60_minutes for row in rows]),
        np.array([float("nan") if row.p is None else row.p for row in rows]),
    )


def rolling_folds(train, validation, admit, plan):
    middle = int(datetime.fromisoformat(plan["rolling_cut_utc"]).timestamp())
    gap = plan["rolling_gap_hours"] * 3600
    rows = validation.select("epoch", LABEL).orderBy("epoch").collect()
    times = np.array([row.epoch for row in rows])
    labels = np.array([row[LABEL] for row in rows])
    gap_rows = (times >= middle - gap) & (times < middle + gap)
    episode_ids = np.cumsum(episode_starts(times, labels))
    removed = (labels == 1) & np.isin(episode_ids, episode_ids[gap_rows & (labels == 1)])
    movable = validation.where(~F.col("epoch").isin(times[removed].tolist())) if removed.any() else validation
    first = movable.where(F.col("epoch") < middle - gap).where(admit)
    second = movable.where(F.col("epoch") >= middle + gap).where(admit)
    return [
        (train.where(admit).cache(), first.cache()),
        (train.where(admit).unionByName(first).cache(), second.cache()),
    ]


def tune(folds, plan):
    comparison = []
    extra_candidates = [
        {**candidate, "family": "gbt"} for candidate in plan.get("extra_gbt_candidates", [])
    ]
    for candidate in [*CANDIDATES, *extra_candidates]:
        started = time.monotonic()
        scores = []
        for train, validation in folds:
            scored = probabilities(fit(train, candidate), validation).join(
                validation.select("epoch", LABEL), "epoch"
            ).collect()
            scores.append(average_precision(np.array([row[LABEL] for row in scored]),
                                            np.array([row.p for row in scored])))
        comparison.append({
            **candidate, "fold_average_precision": scores, "mean_average_precision": float(np.mean(scores)),
            "elapsed_seconds": round(time.monotonic() - started, 2),
        })
        print(comparison[-1], flush=True)
    best = max(comparison, key=lambda row: row["mean_average_precision"])
    comparable = [
        row for row in comparison
        if best["mean_average_precision"] - row["mean_average_precision"]
        <= plan["simpler_model_average_precision_tolerance"]
        and all(a - b <= plan["simpler_model_fold_tolerance"]
                for a, b in zip(best["fold_average_precision"], row["fold_average_precision"]))
    ]
    selected = min(comparable, key=lambda row: (
        row["family"] != "lr", len(FEATURE_SETS[row["features"]]), -row["mean_average_precision"]
    ))
    return selected, comparison


def choose_alert_policy(arrays, plan, days):
    times, labels, count, recent, p = arrays
    thresholds = np.unique(np.r_[np.geomspace(0.001, 0.1, 45), np.linspace(0.1, 1, 91)])
    options = []
    for minimum in plan["minimum_bz_minutes_options"]:
        eligible = (count >= minimum) & (recent >= plan["minimum_recent_bz_minutes"]) & np.isfinite(p)
        for threshold in thresholds:
            metrics = alert_metrics(times, labels, eligible & (p >= threshold), eligible, days)
            options.append({
                "minimum_bz_minutes": minimum, "minimum_recent_bz_minutes": plan["minimum_recent_bz_minutes"],
                "probability_threshold": float(threshold), **metrics,
            })
    acceptance = plan["acceptance"]
    qualified = [entry for entry in options if meets_acceptance(entry, acceptance)]
    allowed = qualified or [
        entry for entry in options
        if entry["false_alert_blocks_per_30_days"] <= acceptance["max_false_alert_blocks_per_30_days"]
    ]
    selected = max(allowed, key=lambda row: (
        row["onset_recall"], row["episode_recall"], row["f1"], row["forecast_coverage"],
        -row["false_alert_blocks_per_30_days"],
    ))
    return {**selected, "meets_acceptance": bool(qualified)}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def train_and_freeze(spark, args):
    if args.output.exists():
        raise FileExistsError(args.output)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    audit = json.loads((args.splits / "audit.json").read_text(encoding="utf-8"))["plan"]
    inputs = data_inputs(args.splits, args.bz_data)
    train, validation = [read_split(spark, args.splits, args.bz_data, name).cache()
                         for name in ("train", "validation")]
    admit = scoreable(plan["minimum_recent_bz_minutes"])
    folds = rolling_folds(train, validation, admit, plan)
    selected, comparison = tune(folds, plan)
    if args.validation_report:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, {
            "experiment_version": plan["version"],
            "spark_version": spark.version,
            "spark_master": spark.sparkContext.master,
            "inputs": inputs,
            "plan": plan,
            "split_boundaries": audit,
            "candidate": selected,
            "rolling_candidates": comparison,
        })
        return
    baselines = []
    for fit_data, eval_data in folds:
        prevalence = fit_data.agg(F.avg(LABEL)).first()[0]
        labels = np.array([row[LABEL] for row in eval_data.select(LABEL).collect()])
        baselines.append({"training_prevalence": prevalence,
                          **probability_metrics(labels, np.full(len(labels), prevalence))})
        fit_data.unpersist()
        eval_data.unpersist()
    training = train.where(admit)
    baseline = training.agg(F.avg(LABEL)).first()[0]
    model = fit(training, selected)
    arrays = scoring_rows(validation.join(probabilities(model, validation.where(admit)), "epoch", "left"))
    days = (datetime.fromisoformat(audit["test_start_utc"])
            - datetime.fromisoformat(audit["validation_start_utc"])).days
    policy = choose_alert_policy(arrays, plan, days)
    _, labels, count, recent, p = arrays
    eligible = ((count >= policy["minimum_bz_minutes"])
                & (recent >= policy["minimum_recent_bz_minutes"]) & np.isfinite(p))
    metadata = {
        "model_version": plan["version"], "table_schema": SCHEMA_VERSION,
        "feature_version": MODEL_FEATURE_VERSION, "spark_version": spark.version,
        "spark_master": spark.sparkContext.master,
        "forecast_target": "definitive GFZ Kp >= 14 thirds in [t, t+3h)",
        "inputs": inputs, "candidate": selected, "ordered_features": FEATURE_SETS[selected["features"]],
        "baseline_probability": baseline, "rolling_candidates": comparison, "rolling_baseline": baselines,
        "plan": plan, "split_boundaries": audit, "validation_policy_metrics": policy,
        "validation_probabilities": probability_metrics(labels[eligible], p[eligible]),
        "validation_baseline_probabilities": probability_metrics(
            labels[eligible], np.full(int(eligible.sum()), baseline)
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        result = Path(temp) / "result"
        result.mkdir()
        model.write().save((result / "pipeline").as_uri())
        write_json(result / "selection.json", metadata)
        result.rename(args.output)
    print({"selected": selected, "validation": policy}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", type=Path, default=Path("data/processed/kp-evaluation"))
    parser.add_argument("--bz-data", type=Path, default=Path("data/processed/kp-bz-features"))
    parser.add_argument("--plan", type=Path, default=Path(__file__).with_name("kp_model_plan.json"))
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, default=Path("models/kp-g1-v1"))
    destination.add_argument("--validation-report", type=Path, metavar="PATH",
                             help="Write the rolling comparison to JSON without fitting a final model.")
    args = parser.parse_args()
    args.output = (args.validation_report or args.output).resolve()
    args.splits = args.splits.resolve()
    args.bz_data = args.bz_data.resolve()
    spark = spark_session("Train and select Kp model")
    try:
        train_and_freeze(spark, args)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
