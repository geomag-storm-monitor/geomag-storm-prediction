"""Tests of the forecast computation. They need Spark; see apps/streaming/README.md."""

import unittest
from datetime import datetime, timedelta, timezone

from pyspark.sql import SparkSession, functions as F

from apps.streaming.src import forecast
from ml.training.build_kp_table import assemble_table
from ml.training.train_kp_model import FEATURE_SETS, LABEL, fit
from packages.contracts.src import messages
from packages.contracts.src.kp import LABEL_SCHEMA, MEASUREMENT_SCHEMA
from packages.features.src.kp import summarize_bz

START = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)  # start of the forecast block


def message(kind, minutes_before, values, run_id=None, quality=0, received_after=1, source="SOLAR1"):
    """A measurement taken minutes_before the block, received received_after minutes later."""
    measured = START - timedelta(minutes=minutes_before)
    source = messages.SIMULATOR_SOURCE if run_id else source
    text = measured.strftime(messages.TIME_FORMAT)
    result = {
        "schema_version": messages.MEASUREMENT_VERSION,
        "event_id": messages.measurement_event_id(source, kind, text, run_id),
        "kind": kind,
        "measurement_time_utc": text,
        "received_at_utc": (measured + timedelta(minutes=received_after)).strftime(messages.TIME_FORMAT),
        "source": source,
        "quality": None if run_id else quality,
        "is_simulated": run_id is not None,
        "run_id": run_id,
        **dict(zip(messages.VALUE_FIELDS[kind], values)),
    }
    messages.validate_measurement(result)
    return result


def mag(minutes_before, bz=-3.0, **options):
    return message("mag", minutes_before, (bz,), **options)


def plasma(minutes_before, speed=450.0, density=5.0, **options):
    return message("plasma", minutes_before, (speed, density), **options)


def tiny_model(spark):
    """A tiny model of the same shape as the real one, which Git does not contain."""
    columns = FEATURE_SETS["full"]
    rows = [tuple([float(label * 5 + i) for i in range(len(columns))]) + (label,)
            for label in (0, 1, 0, 1)]
    model = fit(spark.createDataFrame(rows, [*columns, LABEL]),
                {"family": "lr", "features": "full", "regParam": 0.1})
    selection = {
        "model_version": "test-model", "feature_version": "kp-features-v2",
        "ordered_features": list(columns),
        "validation_policy_metrics": {"probability_threshold": 0.5, "minimum_bz_minutes": 1,
                                      "minimum_recent_bz_minutes": 1},
    }
    return model, selection


class ForecastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("forecast tests")
                     .config("spark.sql.session.timeZone", "UTC")
                     .config("spark.sql.shuffle.partitions", "2")
                     .config("spark.ui.enabled", "false").getOrCreate())
        cls.model, cls.selection = tiny_model(cls.spark)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def features(self, batch, run_id=None):
        frame = forecast.measurement_frame(self.spark, batch)
        return forecast.compute_features(forecast.input_measurements(frame, START, run_id), START)

    def forecast(self, batch, run_id=None, start=START):
        return forecast.forecast_message(
            self.spark, self.model, self.selection,
            forecast.measurement_frame(self.spark, batch), start,
            start + timedelta(seconds=30), run_id)

    def test_features_equal_those_of_the_training_code(self):
        batch = [mag(170, 2.0), mag(100, -8.0), mag(45, -1.0), mag(10, 4.0),
                 plasma(170, 400.0, 3.0), plasma(30, 600.0, 9.0),
                 mag(10, 4.0, source="OTHER"), mag(45, 7.0, source="OTHER")]  # a conflicting minute
        # The training path: one table with a column per value, as build_kp_table reads it.
        rows = [{"measurement_time_utc": m["measurement_time_utc"], "received_at_utc": None,
                 "bz_gsm_nt": m.get("bz_gsm_nt"), "speed_km_s": m.get("speed_km_s"),
                 "density_cm3": m.get("density_cm3")} for m in batch]
        table = self.spark.createDataFrame(rows, "measurement_time_utc STRING, received_at_utc STRING, "
                                           "bz_gsm_nt DOUBLE, speed_km_s DOUBLE, density_cm3 DOUBLE")
        table = table.select(*[F.col(f.name).cast(f.dataType).alias(f.name) for f in MEASUREMENT_SCHEMA])
        labels = self.spark.createDataFrame([], LABEL_SCHEMA)
        expected = (assemble_table(self.spark, table, labels, START, START + timedelta(hours=3))
                    .join(summarize_bz(table), "forecast_time_utc", "left").first().asDict())
        actual = self.features(batch)
        self.assertEqual(actual, {name: expected[name] for name in actual})
        self.assertEqual((actual["bz_minutes"], actual["bz_min_nt"]), (3, -8.0))

    def test_the_window_includes_its_start_and_excludes_its_end(self):
        features = self.features([mag(181, -50.0), mag(180, -2.0), mag(1, -4.0), mag(0, -60.0)])
        self.assertEqual((features["bz_minutes"], features["bz_min_nt"]), (2, -4.0))

    def test_late_and_repeated_deliveries(self):
        late = mag(30, -40.0, received_after=31)  # arrived after the block had started
        first = mag(20, -5.0)
        repeated = {**mag(20, -30.0, received_after=2)}
        features = self.features([late, repeated, first, first])
        self.assertEqual((features["bz_minutes"], features["bz_gsm_mean_nt"]), (1, -5.0))

    def test_only_accepted_quality_enters_the_features(self):
        self.assertEqual(self.features([mag(5, quality=1), mag(6, quality=None)])["bz_minutes"], 0)
        self.assertEqual(self.features([mag(5, run_id="demo")], "demo")["bz_minutes"], 1)

    def test_real_and_simulated_data_are_not_mixed(self):
        batch = [mag(5, -2.0), mag(6, -9.0, run_id="demo")]
        self.assertEqual(self.features(batch)["bz_min_nt"], -2.0)
        self.assertEqual(self.features(batch, "demo")["bz_min_nt"], -9.0)

    def test_a_forecast_message(self):
        result = self.forecast([mag(5), plasma(5)])
        self.assertEqual(result["status"], "forecast")
        self.assertEqual(result["event_id"], "test-model:2026-12-08T12:00:00Z:live")
        self.assertEqual(result["target_end_utc"], "2026-12-08T15:00:00Z")
        self.assertEqual(result["sources"], ["SOLAR1"])
        self.assertIs(result["above_threshold"], result["probability_g1_plus"] >= 0.5)

    def test_without_recent_bz_there_is_no_probability(self):
        result = self.forecast([mag(61), plasma(5)])
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["probability_g1_plus"])
        self.assertEqual(result["features"]["bz_minutes"], 1)

    def test_no_data_at_all(self):
        self.assertEqual(self.forecast([])["sources"], [])
        simulated = self.forecast([], "demo")
        self.assertEqual((simulated["status"], simulated["sources"]), ("insufficient_data", ["simulator"]))
        self.assertEqual(simulated["features"]["bz_negative_minutes"], 0)

    def test_a_start_between_blocks_is_rejected(self):
        with self.assertRaises(ValueError):
            self.forecast([mag(5)], start=START + timedelta(hours=1))


if __name__ == "__main__":
    unittest.main()
