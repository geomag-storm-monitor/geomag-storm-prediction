"""Evaluate one frozen model and policy on the 2025 holdout."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from pyspark.ml import PipelineModel
from pyspark.sql import functions as F

from ml.evaluation.kp_metrics import alert_metrics, meets_acceptance, probability_metrics
from ml.training.train_kp_model import (
    LABEL, data_inputs, digest, probabilities, read_split, scoring_rows, spark_session, write_json,
)


def evaluate(spark, args):
    if args.output.exists():
        raise FileExistsError(args.output)
    frozen_path = args.model / "selection.json"
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    if frozen["inputs"] != data_inputs(args.splits, args.bz_data):
        raise ValueError("The frozen selection belongs to different data")
    policy = frozen["validation_policy_metrics"]
    acceptance = frozen["plan"]["acceptance"]
    model = PipelineModel.load((args.model / "pipeline").as_uri())
    test = read_split(spark, args.splits, args.bz_data, "test")
    quality = (
        (F.col("bz_minutes") >= policy["minimum_bz_minutes"])
        & (F.col("bz_recent_60_minutes") >= policy["minimum_recent_bz_minutes"])
    )
    scored = test.join(probabilities(model, test.where(quality)), "epoch", "left").cache()
    try:
        times, labels, _, _, p = scoring_rows(scored)
        eligible = np.isfinite(p)
        cutoff = policy["probability_threshold"]
        bounds = frozen["split_boundaries"]
        days = (datetime.fromisoformat(bounds["forecast_end_utc"])
                - datetime.fromisoformat(bounds["test_start_utc"])).days
        alerts = alert_metrics(times, labels, eligible & (p >= cutoff), eligible, days)
        reliability = probability_metrics(labels[eligible], p[eligible])
        report = {
            "model_version": frozen["model_version"], "selection_sha256": digest(frozen_path),
            "test_start_utc": bounds["test_start_utc"], "end_exclusive_utc": bounds["forecast_end_utc"],
            "probability_threshold": cutoff,
            "minimum_bz_minutes": policy["minimum_bz_minutes"],
            "minimum_recent_bz_minutes": policy["minimum_recent_bz_minutes"],
            "acceptance": acceptance,
            "validation_met_acceptance": policy["meets_acceptance"],
            "holdout_met_acceptance": meets_acceptance(alerts, acceptance),
            "average_precision_above_baseline": reliability["average_precision"] > float(labels[eligible].mean()),
            "alerts": alerts,
            "probabilities": reliability,
            "baseline_probabilities": probability_metrics(
                labels[eligible], np.full(int(eligible.sum()), frozen["baseline_probability"])
            ),
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output.parent) as temp:
            result = Path(temp) / "result"
            result.mkdir()
            (
                scored.select(
                    "forecast_time_utc", "target_end_utc", LABEL, "bz_minutes", "bz_recent_60_minutes",
                    F.col("p").alias("probability_g1_plus"),
                    F.when(F.col("p").isNull(), "insufficient_data").otherwise("forecast").alias("status"),
                    (F.col("p") >= cutoff).alias("alert"),
                ).write.parquet((result / "test_scores.parquet").as_uri())
            )
            write_json(result / "test_report.json", report)
            result.rename(args.output)
        print(json.dumps(report, indent=2), flush=True)
    finally:
        scored.unpersist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", type=Path, default=Path("data/processed/kp-evaluation"))
    parser.add_argument("--bz-data", type=Path, default=Path("data/processed/kp-bz-features"))
    parser.add_argument("--model", type=Path, default=Path("models/kp-g1-v1"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-model-v1-test"))
    args = parser.parse_args()
    for key in ("splits", "bz_data", "model", "output"):
        setattr(args, key, getattr(args, key).resolve())
    spark = spark_session("Evaluate frozen Kp model")
    try:
        evaluate(spark, args)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
