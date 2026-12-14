"""Compare kp-g1-v3 and kp-g1-v4 on validation folds A, B and C (comparison_with_v3 of kp_model_plan_v4.json).

v4 comes from its validation report (train_kp_model_v3 with the v4 plan). v3 is rebuilt from
its own plan, table and validation report: the chosen v3 candidate is fitted again on every
fold, which must reproduce the recorded v3 fold scores. It is then scored at its frozen
threshold and, for reference only, under the v4 threshold rule; v3 itself does not change.

Only 1998-2025 is read: no 2026 data with labels. Spark only fits and scores, so the script
also runs on Windows, but it is started in the ML container like the other jobs.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from ml.training import train_kp_model_v3 as trainer

SUMMARY = ("average_precision", "no_skill_average_precision", "false_alert_blocks_per_30_days",
           "episode_recall", "onset_recall", "forecast_coverage", "precision", "recall")


def v3_predictions(spark, plan, frame, report):
    """Validation probabilities of the chosen v3 candidate, fitted again fold by fold."""
    candidate = {key: report["candidate"][key] for key in ("family", "regParam", "maxDepth", "maxIter")
                 if key in report["candidate"]}
    eligible = trainer.covered(frame, plan)
    p = np.full(len(frame), np.nan)
    scores = {}
    for fold in plan["folds"]["list"]:
        train, validation = trainer.fold_rows(frame, fold, plan)
        model = trainer.pipeline(candidate, plan).fit(trainer.spark_rows(spark, frame[train], plan))
        rows = validation & eligible
        p[rows] = trainer.predict(spark, model, frame[rows], plan)
        scores[fold["name"]] = trainer.probability_metrics(frame[trainer.LABEL].to_numpy()[rows], p[rows])[
            "average_precision"]
    return p, scores


def summary(validation):
    return {fold: {key: metrics.get(key) for key in SUMMARY} for fold, metrics in validation.items()}


def run(spark, plan_v3_path, table_v3, report_v3_path, plan_v4_path, report_v4_path, output):
    plan_v3 = json.loads(plan_v3_path.read_text(encoding="utf-8"))
    plan_v4 = json.loads(plan_v4_path.read_text(encoding="utf-8"))
    report_v3 = json.loads(report_v3_path.read_text(encoding="utf-8"))
    report_v4 = json.loads(report_v4_path.read_text(encoding="utf-8"))
    if plan_v3["folds"]["list"] != plan_v4["folds"]["list"]:
        raise ValueError("v3 and v4 must be compared on the same folds")
    frame = trainer.load_table(table_v3 / "training.parquet")
    p, scores = v3_predictions(spark, plan_v3, frame, report_v3)
    recorded = report_v3["candidate"]["fold_average_precision"]
    if any(abs(scores[name] - recorded[name]) > 1e-6 for name in recorded):
        raise ValueError(f"The refitted v3 scores {scores} differ from the recorded {recorded}")

    frozen = report_v3["validation_policy_metrics"]["probability_threshold"]
    eligible = trainer.covered(frame, plan_v3) & np.isfinite(p)
    v4_rule = {**plan_v3, "alert_policy": plan_v4["alert_policy"]}
    v3_every_fold = trainer.choose_threshold_in_every_fold(frame, v4_rule, p, eligible)
    result = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "data": plan_v4["comparison_with_v3"]["data"],
        "v3": {"candidate": report_v3["candidate"]["name"], "threshold": frozen,
               "refitted_fold_average_precision": scores,
               "validation": summary(trainer.evaluate(frame, plan_v3, p, frozen))},
        "v3_under_the_v4_rule": {
            "note": "reference only; kp-g1-v3 and its threshold stay frozen",
            "threshold": v3_every_fold["probability_threshold"],
            "meets_acceptance": v3_every_fold["meets_acceptance"],
            "threshold_rule": v3_every_fold["threshold_rule"],
            "folds_missing_acceptance": v3_every_fold.get("folds_missing_acceptance", []),
            "validation": summary(trainer.evaluate(frame, plan_v3, p, v3_every_fold["probability_threshold"])),
        },
        "v4": {"candidate": report_v4["candidate"]["name"],
               "threshold": report_v4["validation_policy_metrics"]["probability_threshold"],
               "meets_acceptance": report_v4["validation_policy_metrics"]["meets_acceptance"],
               "threshold_rule": report_v4["validation_policy_metrics"].get("threshold_rule"),
               "folds_missing_acceptance": report_v4["validation_policy_metrics"].get("folds_missing_acceptance", []),
               "validation": summary(report_v4["validation"])},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def table(result):
    lines = [f"{'model':22} {'fold':7} {'thr':>6} {'PR-AUC':>7} {'FA/30d':>7} {'episode':>8} {'onset':>6} {'cover':>6}"]
    for key in ("v3", "v3_under_the_v4_rule", "v4"):
        part = result[key]
        for fold, m in part["validation"].items():
            lines.append(f"{key:22} {fold:7} {part['threshold']:6.3f} {m['average_precision']:7.3f} "
                         f"{m['false_alert_blocks_per_30_days']:7.2f} {m['episode_recall']:8.2f} "
                         f"{m['onset_recall']:6.2f} {m['forecast_coverage']:6.3f}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan-v3", type=Path, default=Path("ml/training/kp_model_plan_v3.json"))
    parser.add_argument("--table-v3", type=Path, default=Path("data/processed/kp-table-v3"))
    parser.add_argument("--report-v3", type=Path, default=Path("data/processed/kp-model-v3-validation/report.json"))
    parser.add_argument("--plan-v4", type=Path, default=Path("ml/training/kp_model_plan_v4.json"))
    parser.add_argument("--report-v4", type=Path, default=Path("data/processed/kp-model-v4-validation/report.json"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-model-v4-validation/comparison_v3.json"))
    args = parser.parse_args()
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.appName("Compare kp-g1-v3 and kp-g1-v4").master("local[4]")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .config("spark.ui.enabled", "false")
             .getOrCreate())
    try:
        result = run(spark, args.plan_v3, args.table_v3, args.report_v3, args.plan_v4, args.report_v4, args.output)
        print(table(result))
        print(f"Output: {args.output}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
