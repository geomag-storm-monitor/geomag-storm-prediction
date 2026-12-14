"""Tests of the kp-g1-v3 forecast (kp-features-v3). They need Spark; see apps/streaming/README.md."""

import json
import math
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession, functions as F

from apps.streaming.src import forecast
from ml.training import build_kp_table_v3 as table_v3
from ml.training import train_kp_model_v3 as v3
from ml.training.omni_sources import epoch_minute
from packages.contracts.src import messages
from packages.contracts.src.kp import COUPLING_MINUTE_VALUES
from packages.features.src.kp import add_calendar

START = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)  # start of the forecast block
PLAN = json.loads(Path("ml/training/kp_model_plan_v3.json").read_text(encoding="utf-8"))


def message(kind, minutes_before, values, run_id=None, quality=0, received_after=1, source="SOLAR1"):
    measured = START - timedelta(minutes=minutes_before)
    source = messages.SIMULATOR_SOURCE if run_id else source
    text = measured.strftime(messages.TIME_FORMAT)
    result = {
        "schema_version": messages.MEASUREMENT_VERSION,
        "event_id": messages.measurement_event_id(source, kind, text, run_id),
        "kind": kind, "measurement_time_utc": text,
        "received_at_utc": (measured + timedelta(minutes=received_after)).strftime(messages.TIME_FORMAT),
        "source": source, "quality": None if run_id else quality,
        "is_simulated": run_id is not None, "run_id": run_id,
        **dict(zip(messages.VALUE_FIELDS[kind], values)),
    }
    messages.validate_measurement(result)
    return result


def mag(minutes_before, bz=-3.0, by=2.0, **options):
    return message("mag", minutes_before, (bz, by), **options)


def plasma(minutes_before, speed=450.0, density=5.0, **options):
    return message("plasma", minutes_before, (speed, density), **options)


def full_block(minutes=range(1, 181), **options):
    """Bz, By, speed and density in the given minutes before the block."""
    batch = []
    for k in minutes:
        batch += [mag(k, bz=-2.0 - (k % 7), by=1.0 + (k % 3), **options),
                  plasma(k, speed=400.0 + k, density=3.0 + (k % 5) / 2, **options)]
    return batch


def tiny_model(spark):
    """A small kp-g1-v3 pipeline on made-up rows, built like the real one."""
    rng = np.random.default_rng(4)
    features = PLAN["inputs"]["ordered_features"]
    frame = pd.DataFrame({name: rng.normal(size=80) for name in features})
    frame["ey_mean_mv_m"] = np.abs(frame["ey_mean_mv_m"]) * 3
    frame[v3.LABEL] = (frame["ey_mean_mv_m"] > 3).astype(int)
    frame["epoch"] = np.arange(len(frame))
    model = v3.pipeline({"family": "lr", "regParam": 0.1}, PLAN).fit(v3.spark_rows(spark, frame, PLAN))
    selection = {
        "model_version": "test-model-v3", "feature_version": "kp-features-v3",
        "ordered_features": features, "coverage_rule": PLAN["coverage_rule"],
        "validation_policy_metrics": {"probability_threshold": 0.11},
    }
    return model, selection


class ForecastV3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("forecast v3 tests")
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
                                         "kp-features-v3")

    def forecast(self, batch, run_id=None):
        return forecast.forecast_message(self.spark, self.model, self.selection,
                                         forecast.measurement_frame(self.spark, batch), START,
                                         START + timedelta(seconds=30), run_id)

    def table_row(self, batch):
        """The same block through the training path: minute arrays and build_kp_table_v3."""
        first = START - timedelta(hours=3)
        arrays = {name: np.full(180, np.nan) for name in COUPLING_MINUTE_VALUES}
        for m in batch:
            minute = int((datetime.strptime(m["measurement_time_utc"], messages.TIME_FORMAT)
                          .replace(tzinfo=timezone.utc) - first).total_seconds() // 60)
            for name in COUPLING_MINUTE_VALUES:
                if m.get(name) is not None:
                    arrays[name][minute] = m[name]
        found, _ = table_v3.minute_features(self.spark, epoch_minute(first), arrays)
        features = add_calendar(table_v3.spark_features(self.spark, found))
        row = features.drop("forecast_time_utc").first().asDict()
        return {name: (None if isinstance(v, float) and math.isnan(v) else v) for name, v in row.items()}

    def test_features_equal_those_of_the_training_table(self):
        batch = full_block(range(1, 181, 2)) + [mag(4, bz=-6.0, by=None), plasma(8, density=None)]
        expected = self.table_row(batch)
        actual = self.features(batch)
        self.assertEqual(set(actual), set(expected))
        for name, value in expected.items():
            with self.subTest(name):
                if isinstance(value, float):
                    self.assertAlmostEqual(actual[name], value, places=9)
                else:
                    self.assertEqual(actual[name], value)
        self.assertEqual((actual["bz_minutes"], actual["newell_minutes"], actual["pressure_minutes"]),
                         (91, 90, 90))

    def test_late_and_repeated_deliveries_and_window_edges(self):
        batch = full_block(range(1, 181)) + [
            mag(0, bz=-90.0), plasma(181, speed=2000.0),          # outside [t - 3 h, t)
            plasma(30, speed=1500.0, received_after=31)]           # arrived after t
        features = self.features(batch + batch[:20])               # repeated deliveries
        self.assertEqual(features["speed_max_km_s"], 580.0)
        self.assertEqual((features["bz_minutes"], features["plasma_minutes"]), (180, 180))

    def test_a_forecast_message(self):
        result = self.forecast(full_block())
        self.assertEqual(result["status"], "forecast")
        self.assertEqual((result["model_version"], result["feature_version"]), ("test-model-v3", "kp-features-v3"))
        self.assertEqual(set(result["features"]), {*messages.FEATURE_COUNTS_V3, *messages.FEATURE_VALUES_V3})
        self.assertIs(result["above_threshold"], result["probability_g1_plus"] >= 0.11)

    def test_bz_without_by_is_not_enough(self):
        # Old messages without By: 180 minutes of Bz and plasma, but no Newell minute.
        batch = [m for k in range(1, 181) for m in (mag(k, by=None), plasma(k))]
        result = self.forecast(batch)
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual((result["features"]["bz_minutes"], result["features"]["newell_minutes"]), (180, 0))

    def test_the_coverage_rule_counts_joint_minutes(self):
        enough = self.forecast(full_block(range(1, 61)))
        self.assertEqual(enough["status"], "forecast")
        short = self.forecast(full_block(range(1, 60)) + [mag(60)])  # 60 Bz minutes, 59 with plasma
        self.assertEqual(short["status"], "insufficient_data")

    def test_no_data_keeps_the_calendar_of_the_block(self):
        result = self.forecast([], "demo")
        features = result["features"]
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(features["bz_minutes"], 0)
        self.assertIsNone(features["newell_mean"])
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
