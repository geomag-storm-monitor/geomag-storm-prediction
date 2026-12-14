"""Tests of the kp-g1-v3 training rules and a short run on made-up blocks."""

import copy
import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession

from ml.training import train_kp_model_v3 as v3
from packages.contracts.src.kp import COUNTS_V3, FEATURES_V3, TRAINING_COLUMNS_V3

PLAN = json.loads((Path(v3.__file__).with_name("kp_model_plan_v3.json")).read_text(encoding="utf-8"))
BLOCK = pd.Timedelta(hours=3)


def table(start, end, seed=3):
    """Made-up blocks: G1+ when a hidden driver is high; newell_mean carries it with noise."""
    rng = np.random.default_rng(seed)
    times = pd.date_range(start, end, freq="3h", inclusive="left", tz="UTC")
    n = len(times)
    driver = rng.normal(size=n)
    frame = pd.DataFrame({"forecast_time_utc": times})
    for name in FEATURES_V3:
        frame[name] = rng.normal(size=n)
    frame["newell_mean"] = driver + rng.normal(scale=0.5, size=n)
    frame["bz_minutes"] = np.where(rng.random(n) < 0.05, 10, 180)
    frame["plasma_minutes"] = 180
    frame["newell_minutes"] = np.minimum(frame["bz_minutes"], 180)
    frame["pressure_minutes"] = 180
    frame.loc[rng.random(n) < 0.03, "newell_minutes"] = 40  # Bz without By in most minutes
    frame.loc[rng.random(n) < 0.02, "ey_mean_mv_m"] = np.nan
    frame["label_g1_plus"] = (driver > 1.6).astype(int)
    frame["kp_thirds"] = np.where(frame["label_g1_plus"] == 1, 15, 6)
    frame["input_start_utc"] = frame["forecast_time_utc"] - BLOCK
    frame["target_end_utc"] = frame["forecast_time_utc"] + BLOCK
    for name, value in (("feature_version", "kp-features-v3"), ("wind_source", "test"),
                        ("kp_source", "test"), ("is_simulated", False)):
        frame[name] = value
    return frame[list(TRAINING_COLUMNS_V3)]


def small_plan():
    plan = copy.deepcopy(PLAN)
    plan["folds"]["list"] = [
        {"name": "A", "train_start_utc": "2010-01-01T00:00:00Z",
         "validation_start_utc": "2012-01-01T00:00:00Z", "validation_end_utc": "2013-01-01T00:00:00Z"},
        {"name": "B", "train_start_utc": "2010-01-01T00:00:00Z",
         "validation_start_utc": "2013-01-01T00:00:00Z", "validation_end_utc": "2014-01-01T00:00:00Z"},
    ]
    plan["candidates"]["logistic_regression"]["regParam"] = [0.01]
    plan["candidates"]["gbt"] = {"maxDepth": [2], "maxIter": [5], "stepSize": 0.1}
    plan["candidates"]["count"] = 2
    return plan


def row(family, mean, folds, **settings):
    return {"family": family, **settings, "mean_average_precision": mean,
            "fold_average_precision": dict(zip("ABC", folds))}


class RulesTest(unittest.TestCase):
    def test_the_plan_has_seven_candidates_in_simplicity_order(self):
        v3.check_plan(PLAN)
        found = v3.candidates(PLAN)
        self.assertEqual(len(found), 7)
        self.assertEqual([c["family"] for c in found], ["lr"] * 3 + ["gbt"] * 4)

    def test_a_plan_reaching_2026_or_with_other_inputs_is_refused(self):
        late = copy.deepcopy(PLAN)
        late["folds"]["list"][-1]["validation_end_utc"] = "2026-04-01T00:00:00Z"
        other = copy.deepcopy(PLAN)
        other["inputs"]["ordered_features"] = [*FEATURES_V3]
        for plan in (late, other):
            with self.assertRaises(ValueError):
                v3.check_plan(plan)

    def test_training_ends_a_day_before_validation_and_skips_thin_blocks(self):
        frame = table("2011-12-25", "2012-01-03")
        frame["epoch"] = (frame["forecast_time_utc"] - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)
        frame.loc[0, "bz_minutes"] = 10
        train, validation = v3.fold_rows(frame, small_plan()["folds"]["list"][0], small_plan())
        last_train = frame["forecast_time_utc"][train].max()
        self.assertEqual(last_train, pd.Timestamp("2011-12-30T21:00Z"))
        self.assertFalse(train[0])  # below the coverage rule
        self.assertEqual(frame["forecast_time_utc"][validation].min(), pd.Timestamp("2012-01-01T00:00Z"))

    def test_the_coverage_rule_needs_joint_minutes(self):
        frame = table("2011-12-25", "2012-01-03")
        frame.loc[0, ["bz_minutes", "plasma_minutes", "newell_minutes", "pressure_minutes"]] = [180, 180, 59, 180]
        frame.loc[1, ["bz_minutes", "plasma_minutes", "newell_minutes", "pressure_minutes"]] = [180, 180, 180, 59]
        frame.loc[2, ["bz_minutes", "plasma_minutes", "newell_minutes", "pressure_minutes"]] = [60, 60, 60, 60]
        self.assertEqual(list(v3.covered(frame, PLAN)[:3]), [False, False, True])
        plan = copy.deepcopy(PLAN)
        plan["coverage_rule"]["minimum_by_minutes"] = 60
        with self.assertRaises(ValueError):
            v3.check_plan(plan)

    def test_a_simpler_model_wins_within_both_tolerances(self):
        rows = [row("lr", 0.702, (0.70, 0.695, 0.711), regParam=0.01),
                row("gbt", 0.708, (0.71, 0.70, 0.714), maxDepth=3, maxIter=50),
                row("gbt", 0.71, (0.712, 0.70, 0.718), maxDepth=4, maxIter=100)]
        self.assertEqual(v3.choose(rows, PLAN), 0)

    def test_a_fold_much_worse_keeps_the_better_model(self):
        rows = [row("lr", 0.70, (0.66, 0.72, 0.72), regParam=0.01),
                row("gbt", 0.708, (0.71, 0.70, 0.714), maxDepth=3, maxIter=50)]
        self.assertEqual(v3.choose(rows, PLAN), 1)

    def test_fewer_trees_before_smaller_depth(self):
        rows = [row("gbt", 0.71, (0.71, 0.71, 0.71), maxDepth=4, maxIter=50),
                row("gbt", 0.71, (0.71, 0.71, 0.71), maxDepth=3, maxIter=100)]
        self.assertEqual(v3.choose(rows, PLAN), 0)

    def test_the_threshold_meets_the_acceptance_when_it_can(self):
        times = np.arange(400) * 10800
        labels = np.zeros(400, dtype=int)
        labels[[50, 51, 200, 300]] = 1
        p = np.where(labels == 1, 0.8, 0.05)
        p[120] = 0.6  # one false alert above 0.6, below 0.8
        policy = v3.choose_threshold(times, labels, p, np.ones(400, bool), 50, PLAN)
        self.assertTrue(policy["meets_acceptance"])
        self.assertEqual((policy["onset_recall"], policy["false_alert_blocks"]), (1.0, 0))


class EveryFoldThresholdTest(unittest.TestCase):
    """The kp-g1-v4 rule: the threshold must meet the acceptance in every fold."""

    PLAN_V4 = json.loads((Path(v3.__file__).with_name("kp_model_plan_v4.json")).read_text(encoding="utf-8"))

    def frame(self):
        # Fold A: 2012, fold B: 2013 (small_plan). One G1+ episode of 2 blocks per 50 days.
        plan = {**small_plan(), "alert_policy": self.PLAN_V4["alert_policy"]}
        times = pd.date_range("2012-01-01", "2014-01-01", freq="3h", inclusive="left", tz="UTC")
        frame = pd.DataFrame({"epoch": (times - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)})
        labels = np.zeros(len(frame), dtype=int)
        labels[np.arange(100, len(frame), 400)] = 1
        labels[np.arange(101, len(frame), 400)] = 1
        frame["label_g1_plus"] = labels
        for column in ("bz_minutes", "plasma_minutes", "newell_minutes", "pressure_minutes"):
            frame[column] = 180
        in_b = frame["epoch"].to_numpy() >= pd.Timestamp("2013-01-01", tz="UTC").timestamp()
        return plan, frame, labels, in_b

    def test_a_threshold_that_fails_one_fold_is_not_chosen(self):
        plan, frame, labels, in_b = self.frame()
        p = np.where(labels == 1, 0.9, 0.01)
        p[np.flatnonzero(labels == 1)[::2]] = 0.7  # onsets
        p[np.flatnonzero(in_b & (labels == 0))[::20]] = 0.5  # fold B alone: ~12 false alerts per 30 days
        policy = v3.choose_threshold_in_every_fold(frame, plan, p, np.ones(len(frame), bool))
        self.assertTrue(policy["meets_acceptance"])
        self.assertTrue(0.5 < policy["probability_threshold"] <= 0.7)
        self.assertEqual(policy["folds"]["B"]["false_alert_blocks"], 0)
        self.assertEqual(policy["onset_recall"], 1.0)

    def test_the_pooled_rule_would_accept_what_one_fold_refuses(self):
        plan, frame, labels, in_b = self.frame()
        p = np.where(labels == 1, 0.9, 0.01)
        p[np.flatnonzero(labels == 1)[::2]] = 0.5  # onsets only reach 0.5
        p[np.flatnonzero(in_b & (labels == 0))[::20]] = 0.5  # ~12 per 30 days in B, ~6 pooled
        everything = np.ones(len(frame), bool)
        pooled = v3.choose_threshold(frame["epoch"].to_numpy(), labels, p, everything,
                                     v3.validation_days(plan), plan)
        self.assertTrue(pooled["meets_acceptance"])
        self.assertLessEqual(pooled["probability_threshold"], 0.5)
        policy = v3.choose_threshold_in_every_fold(frame, plan, p, everything)
        self.assertFalse(policy["meets_acceptance"])
        self.assertGreater(policy["probability_threshold"], 0.5)
        self.assertLessEqual(policy["folds"]["B"]["false_alert_blocks_per_30_days"], 8)

    def test_the_fallback_keeps_the_false_alert_limit_in_every_fold(self):
        plan, frame, labels, in_b = self.frame()
        p = np.full(len(frame), 0.01)  # no skill: no threshold meets the recall criteria
        p[np.flatnonzero(in_b & (labels == 0))[::20]] = 0.5
        policy = v3.choose_threshold_in_every_fold(frame, plan, p, np.ones(len(frame), bool))
        self.assertFalse(policy["meets_acceptance"])
        self.assertGreater(policy["probability_threshold"], 0.5)  # lowest within 8 per 30 days in B
        self.assertEqual(set(policy["folds_missing_acceptance"]), {"A", "B"})
        self.assertTrue(policy["threshold_rule"].startswith("fallback"))

    def test_the_v4_plan_is_accepted_and_needs_v4_inputs(self):
        v3.check_plan(self.PLAN_V4)
        wrong = copy.deepcopy(self.PLAN_V4)
        wrong["inputs"]["ordered_features"] = [*FEATURES_V3, *COUNTS_V3]
        with self.assertRaises(ValueError):
            v3.check_plan(wrong)
        self.assertIn(self.PLAN_V4["version"], v3.THRESHOLD_IN_EVERY_FOLD)
        self.assertNotIn(PLAN["version"], v3.THRESHOLD_IN_EVERY_FOLD)


class RunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("kp-g1-v3 test")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .config("spark.sql.shuffle.partitions", "2").getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_validation_report_on_made_up_blocks(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "table").mkdir()
            table("2010-01-01", "2014-01-01").to_parquet(root / "table" / "training.parquet", index=False)
            (root / "table" / "provenance.json").write_text('{"schema_version": "kp-training-v3"}')
            (root / "plan.json").write_text(json.dumps(small_plan()))
            report = v3.run(self.spark, root / "plan.json", root / "table", root / "model",
                            validation_report=root / "report.json")
            self.assertTrue((root / "report.json").exists())
            self.assertFalse((root / "model").exists())
        self.assertEqual(len(report["candidates"]), 2)
        for candidate in report["candidates"]:
            self.assertGreater(candidate["mean_average_precision"], 0.3)  # the driver is learnable
        pooled = report["validation"]["pooled"]
        self.assertEqual(pooled["blocks"], (366 + 365) * 8)  # 2012 is a leap year
        self.assertLess(pooled["forecast_coverage"], 1.0)  # thin blocks have no forecast
        self.assertIn("probability_threshold", report["validation_policy_metrics"])
        self.assertEqual(report["ordered_features"], [*FEATURES_V3, *COUNTS_V3])

    def test_a_table_with_2026_is_refused(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "training.parquet"
            table("2025-12-31", "2026-01-02").to_parquet(path, index=False)
            with self.assertRaises(ValueError):
                v3.load_table(path)


if __name__ == "__main__":
    unittest.main()
