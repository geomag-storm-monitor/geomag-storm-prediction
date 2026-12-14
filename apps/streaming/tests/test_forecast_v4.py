"""Tests of the kp-g1-v4 forecast (kp-features-v4). They need Spark; see apps/streaming/README.md."""

import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession

from apps.streaming.src import forecast
from apps.streaming.tests.test_forecast_v3 import START, full_block, mag, plasma
from ml.training import build_kp_table_v3 as table_v3
from ml.training import train_kp_model_v3 as trainer
from ml.training.omni_sources import epoch_minute
from packages.contracts.src import messages
from packages.contracts.src.kp import COUPLING_MINUTE_VALUES, PERCENTILE_V4
from packages.features.src.kp import add_calendar

PLAN = json.loads(Path("ml/training/kp_model_plan_v4.json").read_text(encoding="utf-8"))


def tiny_model(spark):
    """A small kp-g1-v4 pipeline on made-up rows, built like the real one."""
    rng = np.random.default_rng(4)
    features = PLAN["inputs"]["ordered_features"]
    frame = pd.DataFrame({name: rng.normal(size=80) for name in features})
    frame["ey_mean_mv_m"] = np.abs(frame["ey_mean_mv_m"]) * 3
    frame[trainer.LABEL] = (frame["ey_mean_mv_m"] > 3).astype(int)
    frame["epoch"] = np.arange(len(frame))
    model = trainer.pipeline({"family": "lr", "regParam": 0.1}, PLAN).fit(trainer.spark_rows(spark, frame, PLAN))
    selection = {
        "model_version": "test-model-v4", "feature_version": "kp-features-v4",
        "ordered_features": features, "coverage_rule": PLAN["coverage_rule"],
        "validation_policy_metrics": {"probability_threshold": 0.14},
    }
    return model, selection


class ForecastV4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("forecast v4 tests")
                     .config("spark.sql.session.timeZone", "UTC")
                     .config("spark.sql.shuffle.partitions", "2")
                     .config("spark.ui.enabled", "false").getOrCreate())
        cls.model, cls.selection = tiny_model(cls.spark)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def features(self, batch, run_id=None):
        frame = forecast.measurement_frame(self.spark, batch)
        return forecast.compute_features(forecast.input_measurements(frame, START, run_id), START,
                                         "kp-features-v4")

    def forecast(self, batch, run_id=None):
        return forecast.forecast_message(self.spark, self.model, self.selection,
                                         forecast.measurement_frame(self.spark, batch), START,
                                         START + timedelta(seconds=30), run_id)

    def table_row(self, batch):
        """The same block through the training path: minute arrays and build_kp_table_v3 for v4."""
        first = START - timedelta(hours=3)
        arrays = {name: np.full(180, np.nan) for name in COUPLING_MINUTE_VALUES}
        for m in batch:
            minute = int((datetime.strptime(m["measurement_time_utc"], messages.TIME_FORMAT)
                          .replace(tzinfo=timezone.utc) - first).total_seconds() // 60)
            for name in COUPLING_MINUTE_VALUES:
                if m.get(name) is not None:
                    arrays[name][minute] = m[name]
        found, _ = table_v3.minute_features(self.spark, epoch_minute(first), arrays, PERCENTILE_V4)
        features = add_calendar(table_v3.spark_features(self.spark, found))
        row = features.drop("forecast_time_utc").first().asDict()
        return {name: (None if isinstance(v, float) and math.isnan(v) else v) for name, v in row.items()}

    def test_load_model_accepts_v4_and_refuses_v2(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.model.write().save((root / "pipeline").as_uri())
            (root / "selection.json").write_text(json.dumps(self.selection), encoding="utf-8")
            _, selection = forecast.load_model(root)
            self.assertEqual(selection["feature_version"], "kp-features-v4")
            bad = {**self.selection, "coverage_rule": {"minimum_speed_minutes": 60}}
            (root / "selection.json").write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                forecast.load_model(root)
            old = {**self.selection, "feature_version": "kp-features-v2"}  # kp-g1-v1, removed in #50
            (root / "selection.json").write_text(json.dumps(old), encoding="utf-8")
            with self.assertRaises(ValueError):
                forecast.load_model(root)

    def test_features_equal_those_of_the_training_table(self):
        batch = full_block(range(1, 181, 2)) + [mag(4, bz=-6.0, by=None), plasma(8, density=None),
                                                plasma(10, speed=1400.0)]  # a spike
        expected = self.table_row(batch)
        actual = self.features(batch)
        self.assertEqual(set(actual), {*messages.FEATURE_COUNTS_V3, *messages.FEATURE_VALUES_V4})
        self.assertEqual(set(actual), set(expected))
        for name, value in expected.items():
            with self.subTest(name):
                if isinstance(value, float):
                    self.assertAlmostEqual(actual[name], value, places=9)
                else:
                    self.assertEqual(actual[name], value)

    def test_a_single_spike_does_not_raise_the_percentile(self):
        batch = full_block(range(1, 181))
        quiet = self.features(batch)
        spiky = self.features([m for m in batch if not (m["kind"] == "plasma" and m["measurement_time_utc"]
                               == (START - timedelta(minutes=90)).strftime(messages.TIME_FORMAT))]
                              + [plasma(90, speed=1500.0)])
        self.assertAlmostEqual(spiky["speed_p95_km_s"], quiet["speed_p95_km_s"], delta=1.0)
        self.assertLess(spiky["speed_p95_km_s"], 600.0)

    def test_late_and_repeated_deliveries_and_window_edges(self):
        batch = full_block(range(1, 181)) + [
            mag(0, bz=-90.0), plasma(181, speed=2000.0),          # outside [t - 3 h, t)
            plasma(30, speed=1500.0, received_after=31)]           # arrived after t
        features = self.features(batch + batch[:20])               # repeated deliveries
        # Speeds 401..580 km/s, one per minute: the 0.95 percentile of 180 values.
        self.assertAlmostEqual(features["speed_p95_km_s"], np.percentile(np.arange(401, 581), 95))
        self.assertEqual((features["bz_minutes"], features["plasma_minutes"]), (180, 180))

    def test_a_forecast_message(self):
        result = self.forecast(full_block())
        self.assertEqual(result["status"], "forecast")
        self.assertEqual((result["model_version"], result["feature_version"]), ("test-model-v4", "kp-features-v4"))
        self.assertEqual(set(result["features"]), {*messages.FEATURE_COUNTS_V3, *messages.FEATURE_VALUES_V4})
        self.assertIs(result["above_threshold"], result["probability_g1_plus"] >= 0.14)
        self.assertEqual(result["event_id"], "test-model-v4:2026-12-08T12:00:00Z:live")
        self.assertEqual(result["target_end_utc"], "2026-12-08T15:00:00Z")
        self.assertEqual(result["sources"], ["SOLAR1"])

    def test_only_accepted_quality_enters_the_features(self):
        self.assertEqual(self.features([mag(5, quality=1), mag(6, quality=None)])["bz_minutes"], 0)
        self.assertEqual(self.features([mag(5, run_id="demo")], "demo")["bz_minutes"], 1)

    def test_a_start_between_blocks_is_rejected(self):
        frame = forecast.measurement_frame(self.spark, full_block())
        start = START + timedelta(hours=1)
        with self.assertRaises(ValueError):
            forecast.forecast_message(self.spark, self.model, self.selection, frame, start,
                                      start + timedelta(seconds=30))

    def test_bz_without_by_is_not_enough(self):
        batch = [m for k in range(1, 181) for m in (mag(k, by=None), plasma(k))]
        result = self.forecast(batch)
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual((result["features"]["bz_minutes"], result["features"]["newell_minutes"]), (180, 0))

    def test_the_coverage_rule_counts_joint_minutes(self):
        self.assertEqual(self.forecast(full_block(range(1, 61)))["status"], "forecast")
        short = self.forecast(full_block(range(1, 60)) + [mag(60)])  # 60 Bz minutes, 59 with plasma
        self.assertEqual(short["status"], "insufficient_data")

    def test_no_data_keeps_the_calendar_of_the_block(self):
        self.assertEqual(self.forecast([])["sources"], [])
        result = self.forecast([], "demo")
        features = result["features"]
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(features["bz_minutes"], 0)
        self.assertIsNone(features["speed_p95_km_s"])
        frame = self.spark.createDataFrame([(START,)], "forecast_time_utc TIMESTAMP")
        calendar = add_calendar(frame).first()
        self.assertAlmostEqual(features["doy_cos"], calendar.doy_cos, places=12)
        self.assertAlmostEqual(features["ut_cos"], calendar.ut_cos, places=12)

    def test_a_simulated_run_uses_its_own_data(self):
        result = self.forecast(full_block(run_id="demo") + full_block(range(1, 30)), "demo")
        self.assertEqual((result["status"], result["sources"]), ("forecast", ["simulator"]))
        self.assertEqual(result["features"]["bz_minutes"], 180)


if __name__ == "__main__":
    unittest.main()
