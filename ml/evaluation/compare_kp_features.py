"""Compare feature subsets of the Kp classifier on the 2023 and 2024 validation folds.

The comparison is exploratory: it reads only the train and validation splits, never the 2025
test, and fits no model that is saved.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
from pyspark.sql import functions as F

from ml.evaluation.kp_metrics import average_precision
from ml.training import train_kp_model as training
from packages.contracts.src.kp import BZ_FEATURES

BZ_MEAN = ("bz_gsm_mean_nt", "bz_minutes")
BZ = BZ_MEAN + BZ_FEATURES
SPEED = ("speed_mean_km_s", "speed_minutes")
DENSITY = ("density_mean_cm3", "density_minutes")
# Speed times the southward part of Bz, from the mean and from the minimum of Bz.
VBS = {"vbs_mean": "bz_gsm_mean_nt", "vbs_min": "bz_min_nt"}
REFERENCE = "full"
REFERENCE_REG = 0.01

SUBSETS = {
    REFERENCE: BZ + SPEED + DENSITY,
    "no_counts": ("bz_gsm_mean_nt", "bz_min_nt", "bz_negative_minutes", "bz_recent_60_mean_nt",
                  "speed_mean_km_s", "density_mean_cm3"),
    "full_vbs": BZ + SPEED + DENSITY + tuple(VBS),
    "four": ("bz_min_nt", "bz_recent_60_mean_nt", "speed_mean_km_s", "density_mean_cm3"),
    "bz_speed": BZ + SPEED,
    "bz_speed_vbs": BZ + SPEED + tuple(VBS),
    "bz_density": BZ + DENSITY,
    "three": ("bz_min_nt", "bz_recent_60_mean_nt", "speed_mean_km_s"),
    "recent_min_speed": ("bz_min_nt", "bz_recent_60_mean_nt", "bz_recent_60_minutes") + SPEED,
    "vbs_only": tuple(VBS) + ("bz_minutes", "speed_minutes"),
    "bz_only": BZ,
    "min_bz_speed": ("bz_min_nt", "bz_minutes") + SPEED,
    "min_bz": ("bz_min_nt", "bz_minutes"),
    "mean_bz_speed": BZ_MEAN + SPEED,
    "speed_density": SPEED + DENSITY,
    "speed_only": SPEED,
}
GBT_SUBSETS = (REFERENCE, "bz_speed", "three", "full_vbs")


def candidates():
    logistic = [{"family": "lr", "features": name, "regParam": reg}
                for name in SUBSETS for reg in (0.0, 0.01, 0.1)]
    trees = [{"family": "gbt", "features": name, "maxDepth": depth, "maxIter": iterations}
             for name in GBT_SUBSETS for depth, iterations in ((2, 12), (3, 24))]
    return logistic + trees


def with_vbs(frame):
    for name, source in VBS.items():
        bz = F.col(source)
        # F.greatest would turn a missing Bz into zero, so the null is kept explicitly.
        south = F.when(bz < 0, -bz).when(bz.isNotNull(), 0.0)
        frame = frame.withColumn(name, south * F.col("speed_mean_km_s"))
    return frame


def week_samples(times, draws, generator):
    """Row indexes of bootstrap samples that resample whole calendar weeks."""
    weeks = times // (7 * 86400)
    groups = [np.flatnonzero(weeks == week) for week in np.unique(weeks)]
    return [np.concatenate([groups[i] for i in generator.integers(0, len(groups), len(groups))])
            for _ in range(draws)]


def interval(predictions, reference, samples):
    """Return the paired 95% AP difference interval and the number of draws used."""
    differences = 0
    for (_, labels, p), (_, reference_labels, reference_p), fold in zip(predictions, reference, samples):
        if not np.array_equal(labels, reference_labels):
            raise ValueError("The compared predictions cover different blocks")
        # A draw contributes to the mean only if AP is defined in every fold.
        differences = differences + np.array([
            average_precision(labels[i], p[i]) - average_precision(labels[i], reference_p[i])
            if labels[i].any() else np.nan
            for i in fold
        ])
    valid = differences[np.isfinite(differences)] / len(samples)
    bounds = np.percentile(valid, [2.5, 97.5]).tolist() if len(valid) else None
    return bounds, len(valid)


def compare(spark, splits, bz_data, plan, draws):
    # training.fit reads the column names of a candidate from this table.
    training.FEATURE_SETS.update(SUBSETS)
    train, validation = [with_vbs(training.read_split(spark, splits, bz_data, name)).cache()
                         for name in ("train", "validation")]
    admit = training.scoreable(plan["minimum_recent_bz_minutes"])
    folds = training.rolling_folds(train, validation, admit, plan)

    best, reference = {}, None
    for candidate in candidates():
        predictions = []
        for fit_data, eval_data in folds:
            rows = (training.probabilities(training.fit(fit_data, candidate), eval_data)
                    .join(eval_data.select("epoch", training.LABEL), "epoch")
                    .orderBy("epoch").collect())
            predictions.append((np.array([row.epoch for row in rows]),
                                np.array([row[training.LABEL] for row in rows]),
                                np.array([row.p for row in rows])))
        scores = [average_precision(labels, p) for _, labels, p in predictions]
        result = {**candidate, "fold_average_precision": scores,
                  "mean_average_precision": float(np.mean(scores)), "predictions": predictions}
        key = (candidate["family"], candidate["features"])
        if key not in best or result["mean_average_precision"] > best[key]["mean_average_precision"]:
            best[key] = result
        if candidate["features"] == REFERENCE and candidate.get("regParam") == REFERENCE_REG:
            reference = result
        print(candidate, [round(score, 3) for score in scores], flush=True)

    generator = np.random.default_rng(0)
    samples = [week_samples(times, draws, generator) for times, _, _ in reference["predictions"]]
    # Alert metrics as for the frozen model: fit on training, choose the threshold on validation.
    audit = json.loads((splits / "audit.json").read_text(encoding="utf-8"))["plan"]
    days = (datetime.fromisoformat(audit["test_start_utc"])
            - datetime.fromisoformat(audit["validation_start_utc"])).days
    rows = []
    for result in sorted(best.values(), key=lambda row: -row["mean_average_precision"]):
        model = training.fit(train.where(admit), result)
        arrays = training.scoring_rows(validation.join(
            training.probabilities(model, validation.where(admit)), "epoch", "left"))
        policy = training.choose_alert_policy(arrays, plan, days)
        bounds, draws_used = interval(result["predictions"], reference["predictions"], samples)
        rows.append({
            **{key: value for key, value in result.items() if key != "predictions"},
            "columns": list(SUBSETS[result["features"]]),
            "difference_to_reference": (result["mean_average_precision"]
                                        - reference["mean_average_precision"]),
            "difference_interval_95": bounds,
            "bootstrap_draws_used": draws_used,
            "alert_policy": policy,
        })
    return {
        "inputs": training.data_inputs(splits, bz_data),
        "reference": {"features": REFERENCE, "regParam": REFERENCE_REG,
                      "fold_average_precision": reference["fold_average_precision"]},
        "bootstrap_draws": draws,
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", type=Path, default=Path("data/processed/kp-evaluation"))
    parser.add_argument("--bz-data", type=Path, default=Path("data/processed/kp-bz-features"))
    parser.add_argument("--plan", type=Path,
                        default=Path(training.__file__).with_name("kp_model_plan.json"))
    parser.add_argument("--output", type=Path,
                        default=Path("data/processed/kp-feature-comparison/comparison.json"))
    parser.add_argument("--draws", type=int, default=1000, help="bootstrap resamples")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    spark = training.spark_session("Compare Kp feature subsets")
    try:
        report = compare(spark, args.splits.resolve(), args.bz_data.resolve(), plan, args.draws)
    finally:
        spark.stop()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    training.write_json(args.output, report)
    print("features|family|setting|ap2023|ap2024|mean|diff|interval|draws_used|false30|f1|onset")
    for row in report["results"]:
        setting = row.get("regParam", f"{row.get('maxDepth')}/{row.get('maxIter')}")
        policy, (first, second) = row["alert_policy"], row["fold_average_precision"]
        bounds = row["difference_interval_95"]
        interval_text = "n/a" if bounds is None else f"[{bounds[0]:+.3f},{bounds[1]:+.3f}]"
        print(f"{row['features']}|{row['family']}|{setting}|{first:.3f}|{second:.3f}|"
              f"{row['mean_average_precision']:.3f}|{row['difference_to_reference']:+.3f}|"
              f"{interval_text}|{row['bootstrap_draws_used']}|{policy['false_alert_blocks_per_30_days']:.2f}|"
              f"{policy['f1']:.3f}|{policy['onset_recall']:.3f}")


if __name__ == "__main__":
    main()
