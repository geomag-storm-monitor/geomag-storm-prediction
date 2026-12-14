"""Select and freeze the kp-g1-v3 classifier with the plan ml/training/kp_model_plan_v3.json.

1. Each candidate of the plan is trained on every forward fold (training rows end 24 h before
   the fold's validation period) and scored by validation average precision.
2. The simplest candidate within the plan's tolerances of the best one is chosen.
3. Its validation predictions, pooled over the folds, fix the alert threshold.
4. It is refit on all rows of 1998-2025 that meet the coverage rule and saved with
   selection.json.

The same script runs the kp-g1-v4 plan (ml/training/kp_model_plan_v4.json, #48) on the
kp-training-v4 table. Its step 3 is stricter: the threshold must meet the acceptance in every
validation fold, not only on the pooled folds (choose_threshold_in_every_fold).

Blocks below the coverage rule are never trained on; in the alert metrics they count as
blocks without a forecast. The table is read with pandas and Spark only fits and scores, so
--validation-report (steps 1-3, no model saved) also runs on Windows without winutils.exe.
Saving the Spark pipeline needs Linux (the ML container) or Hadoop's Windows binaries.
"""

import argparse
import hashlib
import json
import time
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ml.evaluation.kp_metrics import alert_metrics, meets_acceptance, probability_metrics
from ml.training.spark_runtime import FIT_JOB_GROUP, read_fit_events
from packages.contracts.src.kp import (
    COUNTS_V3, COUNTS_V4, FEATURE_VERSION_V3, FEATURE_VERSION_V4, FEATURES_V3, FEATURES_V4, JOINT_COUNTS_V3,
    TRAINING_SCHEMA_V3, TRAINING_SCHEMA_V4,
)

LABEL = "label_g1_plus"
TEST_START = datetime(2026, 1, 1, tzinfo=UTC)
THRESHOLDS = np.unique(np.r_[np.geomspace(0.001, 0.1, 45), np.linspace(0.1, 1, 91)])
# feature version -> (ordered features, minute counts, table schema)
VERSIONS = {
    FEATURE_VERSION_V3: (FEATURES_V3, COUNTS_V3, TRAINING_SCHEMA_V3),
    FEATURE_VERSION_V4: (FEATURES_V4, COUNTS_V4, TRAINING_SCHEMA_V4),
}
# Model versions whose plan needs the acceptance in every fold (kp_model_plan_v4.json).
THRESHOLD_IN_EVERY_FOLD = {"kp-g1-v4"}


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def epoch(text):
    return int(utc(text).timestamp())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_plan(plan):
    """Refuse a plan that does not match its feature contract (v3 or v4) or reaches 2026."""
    version = plan["table"]["feature_version"]
    if version not in VERSIONS:
        raise ValueError(f"The plan is for {version}, not one of {sorted(VERSIONS)}")
    features, counts, schema = VERSIONS[version]
    if plan["table"]["schema_version"] != schema:
        raise ValueError(f"The plan's table is not {schema}")
    if plan["inputs"]["ordered_features"] != [*features, *counts]:
        raise ValueError(f"The plan's inputs differ from {version}")
    unknown = set(coverage_minimums(plan)) - {*COUNTS_V3, *JOINT_COUNTS_V3}
    if unknown:
        raise ValueError(f"The coverage rule names unknown counts: {sorted(unknown)}")
    for fold in plan["folds"]["list"]:
        if utc(fold["validation_end_utc"]) > TEST_START:
            raise ValueError(f"Fold {fold['name']} reaches the 2026 test period")
    if len(candidates(plan)) != plan["candidates"]["count"]:
        raise ValueError("The candidate count differs from the plan")


def load_table(path):
    """The training table with epoch seconds, oldest first; refuses rows from 2026 on."""
    import pandas as pd

    frame = pd.read_parquet(path)
    if (frame["forecast_time_utc"] >= pd.Timestamp(TEST_START)).any():
        raise ValueError("The table contains forecast times of the 2026 test period")
    frame = frame[frame[LABEL].notna()].copy()
    frame["epoch"] = (frame["forecast_time_utc"] - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)
    frame[LABEL] = frame[LABEL].astype(int)
    return frame.sort_values("epoch").reset_index(drop=True)


def coverage_minimums(plan):
    """{count column: minimum minutes} from the plan's minimum_<count> entries."""
    return {key.removeprefix("minimum_"): value for key, value in plan["coverage_rule"].items()
            if key.startswith("minimum_")}


def covered(frame, plan):
    """Rows that meet every minimum of the coverage rule."""
    keep = np.ones(len(frame), bool)
    for column, minimum in coverage_minimums(plan).items():
        keep &= (frame[column] >= minimum).to_numpy()
    return keep


def fold_rows(frame, fold, plan):
    """Boolean masks: training rows (covered, before the gap) and all validation rows."""
    times = frame["epoch"].to_numpy()
    start = epoch(fold["validation_start_utc"])
    train_end = start - plan["folds"]["gap_hours"] * 3600
    train = (times >= epoch(fold["train_start_utc"])) & (times < train_end) & covered(frame, plan)
    validation = (times >= start) & (times < epoch(fold["validation_end_utc"]))
    return train, validation


def candidates(plan):
    """The plan's candidates, logistic regression first."""
    lr, gbt = plan["candidates"]["logistic_regression"], plan["candidates"]["gbt"]
    return [{"family": "lr", "regParam": reg} for reg in lr["regParam"]] + [
        {"family": "gbt", "maxDepth": depth, "maxIter": trees}
        for depth in gbt["maxDepth"] for trees in gbt["maxIter"]
    ]


def name(candidate):
    if candidate["family"] == "lr":
        return f"lr(regParam={candidate['regParam']})"
    return f"gbt(maxDepth={candidate['maxDepth']}, maxIter={candidate['maxIter']})"


def pipeline(candidate, plan):
    from pyspark.ml import Pipeline
    from pyspark.ml.classification import GBTClassifier, LogisticRegression
    from pyspark.ml.feature import Imputer, VectorAssembler

    features = plan["inputs"]["ordered_features"]
    filled = [f"filled_{feature}" for feature in features]
    settings = plan["candidates"]
    if candidate["family"] == "lr":
        model = LogisticRegression(labelCol=LABEL, regParam=candidate["regParam"],
                                   standardization=settings["logistic_regression"]["standardization"],
                                   maxIter=settings["logistic_regression"]["maxIter"])
    else:
        model = GBTClassifier(labelCol=LABEL, maxDepth=candidate["maxDepth"], maxIter=candidate["maxIter"],
                              stepSize=settings["gbt"]["stepSize"], seed=settings["seed"])
    return Pipeline(stages=[
        Imputer(strategy="median", inputCols=features, outputCols=filled),
        VectorAssembler(inputCols=filled, outputCol="features"),
        model,
    ])


def spark_rows(spark, frame, plan):
    """Spark frame of the model inputs (as doubles), the label and epoch."""
    from pyspark.sql import functions as F

    features = plan["inputs"]["ordered_features"]
    part = frame[["epoch", LABEL, *features]].astype({feature: float for feature in features})
    return spark.createDataFrame(part).select(
        "epoch", F.col(LABEL).cast("double").alias(LABEL), *features)


def fit_candidate(spark, candidate, frame, plan):
    """Tag fit jobs separately from prediction and saving in Spark's event log."""
    context = spark.sparkContext
    context.setJobGroup(FIT_JOB_GROUP, "Fit Kp classifier")
    try:
        return pipeline(candidate, plan).fit(spark_rows(spark, frame, plan))
    finally:
        for key in ("spark.jobGroup.id", "spark.job.description", "spark.job.interruptOnCancel"):
            context.setLocalProperty(key, None)


def predict(spark, model, frame, plan):
    """Probability of G1+ for each row of frame, in its order."""
    from pyspark.ml.functions import vector_to_array

    scored = model.transform(spark_rows(spark, frame, plan)).select(
        "epoch", vector_to_array("probability")[1].alias("p")).toPandas()
    return frame[["epoch"]].merge(scored, on="epoch", how="left")["p"].to_numpy(float)


def compare(spark, frame, plan):
    """Validation predictions of every candidate on every fold.

    Returns the comparison rows and, per candidate, an array of probabilities over the whole
    table (NaN outside validation periods and for blocks below the coverage rule).
    """
    eligible = covered(frame, plan)
    folds = [(fold, *fold_rows(frame, fold, plan)) for fold in plan["folds"]["list"]]
    comparison, predictions = [], []
    for candidate in candidates(plan):
        started = time.monotonic()
        p = np.full(len(frame), np.nan)
        fold_scores = []
        for fold, train, validation in folds:
            model = fit_candidate(spark, candidate, frame[train], plan)
            rows = validation & eligible
            p[rows] = predict(spark, model, frame[rows], plan)
            labels = frame[LABEL].to_numpy()[rows]
            fold_scores.append(probability_metrics(labels, p[rows])["average_precision"])
        comparison.append({
            **candidate, "name": name(candidate),
            "fold_average_precision": dict(zip([fold["name"] for fold, _, _ in folds], fold_scores)),
            "mean_average_precision": float(np.mean(fold_scores)),
            "elapsed_seconds": round(time.monotonic() - started, 1),
        })
        predictions.append(p)
        print(comparison[-1], flush=True)
    return comparison, predictions


def simplicity(row):
    """Sort key: logistic regression first, then fewer trees and smaller depth."""
    return (row["family"] != "lr", row.get("maxIter", 0), row.get("maxDepth", 0))


def choose(comparison, plan):
    """Index of the simplest candidate within the plan's tolerances of the best one."""
    rule = plan["model_choice"]
    best = max(comparison, key=lambda row: row["mean_average_precision"])
    comparable = [
        index for index, row in enumerate(comparison)
        if best["mean_average_precision"] - row["mean_average_precision"]
        <= rule["simpler_model_average_precision_tolerance"]
        and all(best["fold_average_precision"][fold] - score <= rule["simpler_model_fold_tolerance"]
                for fold, score in row["fold_average_precision"].items())
    ]
    return min(comparable, key=lambda index: (*simplicity(comparison[index]),
                                              -comparison[index]["mean_average_precision"]))


def validation_days(plan):
    return sum((utc(f["validation_end_utc"]) - utc(f["validation_start_utc"])).days
               for f in plan["folds"]["list"])


def choose_threshold(times, labels, p, eligible, days, plan):
    """The alert threshold of the plan, from pooled validation blocks (all of them)."""
    policy = plan["alert_policy"]
    acceptance = policy["acceptance"]
    options = [{"probability_threshold": float(threshold),
                **alert_metrics(times, labels, eligible & (p >= threshold), eligible, days)}
               for threshold in THRESHOLDS]
    qualified = [entry for entry in options if meets_acceptance(entry, acceptance)]
    allowed = qualified or [entry for entry in options if entry["false_alert_blocks_per_30_days"]
                            <= acceptance["max_false_alert_blocks_per_30_days"]]
    if not allowed:
        raise ValueError("No threshold keeps false alerts within the plan's limit")
    selected = max(allowed, key=lambda row: (row["onset_recall"], row["episode_recall"], row["f1"]))
    return {**selected, "meets_acceptance": bool(qualified)}


def choose_threshold_in_every_fold(frame, plan, p, eligible):
    """The alert threshold of a plan that needs the acceptance in each validation fold.

    A threshold qualifies when it meets the acceptance in every fold separately; among those
    the highest pooled onset recall wins, then episode recall, then F1. Without any, the lowest
    threshold with at most the false-alert limit in every fold is used, and the folds that
    miss a recall or coverage criterion are named.
    """
    acceptance = plan["alert_policy"]["acceptance"]
    limit = acceptance["max_false_alert_blocks_per_30_days"]
    times, labels = frame["epoch"].to_numpy(), frame[LABEL].to_numpy()
    folds = [(fold["name"], fold_rows(frame, fold, plan)[1],
              (utc(fold["validation_end_utc"]) - utc(fold["validation_start_utc"])).days)
             for fold in plan["folds"]["list"]]
    pooled = np.any([rows for _, rows, _ in folds], axis=0)
    options = []
    for threshold in THRESHOLDS:
        alerts = eligible & (p >= threshold)
        per_fold = {name: alert_metrics(times[rows], labels[rows], alerts[rows], eligible[rows], days)
                    for name, rows, days in folds}
        options.append({
            "probability_threshold": float(threshold),
            **alert_metrics(times[pooled], labels[pooled], alerts[pooled], eligible[pooled], validation_days(plan)),
            "folds": per_fold,
            "meets_acceptance_in_every_fold": all(meets_acceptance(m, acceptance) for m in per_fold.values()),
        })
    qualified = [entry for entry in options if entry["meets_acceptance_in_every_fold"]]
    if qualified:
        selected = max(qualified, key=lambda row: (row["onset_recall"], row["episode_recall"], row["f1"]))
        return {**selected, "meets_acceptance": True, "threshold_rule": "acceptance in every fold"}
    allowed = [entry for entry in options
               if all(m["false_alert_blocks_per_30_days"] <= limit for m in entry["folds"].values())]
    if not allowed:
        raise ValueError("No threshold keeps false alerts within the plan's limit in every fold")
    selected = min(allowed, key=lambda row: row["probability_threshold"])
    missing = [name for name, m in selected["folds"].items() if not meets_acceptance(m, acceptance)]
    return {**selected, "meets_acceptance": False, "folds_missing_acceptance": missing,
            "threshold_rule": "fallback: lowest threshold within the false-alert limit in every fold"}


def evaluate(frame, plan, p, threshold):
    """Per-fold and pooled metrics of validation predictions p at the chosen threshold."""
    eligible_all = covered(frame, plan) & np.isfinite(p)
    labels_all = frame[LABEL].to_numpy()
    times_all = frame["epoch"].to_numpy()
    result = {}
    periods = [(fold["name"], fold_rows(frame, fold, plan)[1],
                (utc(fold["validation_end_utc"]) - utc(fold["validation_start_utc"])).days)
               for fold in plan["folds"]["list"]]
    pooled = np.any([rows for _, rows, _ in periods], axis=0)
    periods.append(("pooled", pooled, validation_days(plan)))
    for label, rows, days in periods:
        eligible, labels = eligible_all[rows], labels_all[rows]
        probabilities = probability_metrics(labels[eligible], p[rows][eligible])
        result[label] = {
            "no_skill_average_precision": float(labels[eligible].mean()) if eligible.any() else None,
            **probabilities,
            **alert_metrics(times_all[rows], labels, eligible & (p[rows] >= threshold), eligible, days),
        }
    return result


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def run(spark, plan_path, table_dir, output, validation_report=None):
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    check_plan(plan)
    destination = validation_report or output
    if destination.exists():
        raise FileExistsError(f"{destination} exists; pass a new path")
    frame = load_table(table_dir / "training.parquet")
    table_provenance = json.loads((table_dir / "provenance.json").read_text(encoding="utf-8"))
    if table_provenance["schema_version"] != plan["table"]["schema_version"]:
        raise ValueError(f"The table is not {plan['table']['schema_version']}")

    comparison, predictions = compare(spark, frame, plan)
    chosen = choose(comparison, plan)
    p = predictions[chosen]
    validation = np.any([fold_rows(frame, f, plan)[1] for f in plan["folds"]["list"]], axis=0)
    eligible = covered(frame, plan) & np.isfinite(p)
    if plan["version"] in THRESHOLD_IN_EVERY_FOLD:
        policy = choose_threshold_in_every_fold(frame, plan, p, eligible)
    else:
        policy = choose_threshold(frame["epoch"].to_numpy()[validation], frame[LABEL].to_numpy()[validation],
                                  p[validation], eligible[validation], validation_days(plan), plan)
    report = {
        "model_version": plan["version"],
        "feature_version": plan["table"]["feature_version"],
        "table_schema": plan["table"]["schema_version"],
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "spark_version": spark.version,
        "forecast_target": plan["table"]["label"],
        "inputs": {"plan_sha256": sha256(plan_path),
                   "table_sha256": sha256(table_dir / "training.parquet"),
                   "table_provenance_sha256": sha256(table_dir / "provenance.json")},
        "plan": plan,
        "candidates": comparison,
        "candidate": comparison[chosen],
        "ordered_features": plan["inputs"]["ordered_features"],
        "coverage_rule": plan["coverage_rule"],
        "validation_policy_metrics": {
            **policy,
            **{f"minimum_{column}": minimum for column, minimum in coverage_minimums(plan).items()},
        },
        "validation": evaluate(frame, plan, p, policy["probability_threshold"]),
        "caveats": [plan["folds"]["caveat"]],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    if validation_report:
        write_json(validation_report, report)
        return report

    training = covered(frame, plan)
    model = fit_candidate(spark, comparison[chosen], frame[training], plan)
    report["final_training"] = {
        "rows": int(training.sum()), "g1_plus_rows": int(frame[LABEL].to_numpy()[training].sum()),
        "first_forecast_utc": frame["forecast_time_utc"][training].min().isoformat(),
        "last_forecast_utc": frame["forecast_time_utc"][training].max().isoformat(),
    }
    with TemporaryDirectory(dir=output.parent) as temp:
        result = Path(temp) / "result"
        result.mkdir()
        model.write().save((result / "pipeline").as_uri())
        write_json(result / "selection.json", report)
        result.rename(output)
    return report


def execute(args):
    from pyspark.sql import SparkSession

    builder = (SparkSession.builder.appName("Train Kp classifier").master(args.master)
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.sql.shuffle.partitions", "4")
               .config("spark.sql.execution.arrow.pyspark.enabled", "true")
               .config("spark.ui.enabled", "false"))
    if args.master.startswith("local"):
        builder.config("spark.driver.memory", "4g")

    events = TemporaryDirectory(prefix="kp-spark-events-") if args.runtime_report else nullcontext()
    with events as directory:
        if directory:
            builder = (builder.config("spark.eventLog.enabled", "true")
                       .config("spark.eventLog.dir", Path(directory).as_uri())
                       .config("spark.eventLog.compress", "false")
                       .config("spark.eventLog.rolling.enabled", "false"))
        start = time.perf_counter()
        spark = builder.getOrCreate()
        try:
            report = run(spark, args.plan.resolve(), args.table.resolve(), args.output.resolve(),
                         args.validation_report.resolve() if args.validation_report else None)
            if directory:
                context = spark.sparkContext
                config = context.getConf()
                runtime = {
                    "application_id": context.applicationId,
                    "master": context.master,
                    "spark_version": spark.version,
                    "default_parallelism": context.defaultParallelism,
                    "sql_shuffle_partitions": int(spark.conf.get("spark.sql.shuffle.partitions")),
                    "executor_cores": config.get("spark.executor.cores"),
                    "executor_memory": config.get("spark.executor.memory"),
                }
        finally:
            spark.stop()
        if directory:
            runtime["elapsed_seconds"] = round(time.perf_counter() - start, 2)
            runtime.update(read_fit_events(Path(directory) / runtime["application_id"]))
            active = sum(executor != "driver" and info["successful_fit_tasks"] > 0
                         for executor, info in runtime["executors"].items())
            runtime["remote_executors_with_successful_fit_tasks"] = active
            args.runtime_report.parent.mkdir(parents=True, exist_ok=True)
            with args.runtime_report.open("x", encoding="utf-8") as stream:
                json.dump(runtime, stream, indent=2, allow_nan=False)
                stream.write("\n")
            if active < args.min_fit_executors:
                raise RuntimeError(f"Only {active} remote executors ran fit tasks; "
                                   f"expected at least {args.min_fit_executors}. See {args.runtime_report}.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=Path(__file__).with_name("kp_model_plan_v3.json"))
    parser.add_argument("--table", type=Path, default=Path("data/processed/kp-table-v3"))
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, default=Path("models/kp-g1-v3"))
    destination.add_argument("--validation-report", type=Path, metavar="PATH",
                             help="Write steps 1-3 to JSON without fitting and saving the final model.")
    parser.add_argument("--master", default="local[4]", help="Spark master URL or local mode")
    parser.add_argument("--runtime-report", type=Path, help="Record Spark executor and fit task activity")
    parser.add_argument("--min-fit-executors", type=int, default=0,
                        help="Require this many remote executors to complete fit tasks")
    args = parser.parse_args()
    if args.min_fit_executors < 0 or (args.min_fit_executors and not args.runtime_report):
        parser.error("--min-fit-executors must be nonnegative and requires --runtime-report when set")
    if args.runtime_report and (args.runtime_report.exists() or
            (args.validation_report and args.runtime_report.resolve() == args.validation_report.resolve())):
        parser.error("--runtime-report must name a new file separate from --validation-report")
    report = execute(args)
    print(json.dumps({"candidate": report["candidate"]["name"],
                      "validation_policy_metrics": report["validation_policy_metrics"],
                      "pooled": report["validation"]["pooled"]}, indent=2, default=str))


if __name__ == "__main__":
    main()
