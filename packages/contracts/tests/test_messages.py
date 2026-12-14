import json
import unittest
from datetime import datetime
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

from packages.contracts.src import kp, messages
from packages.features.src.kp import features_v4

EXAMPLES = Path(__file__).parents[1] / "examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


class MessageContractTest(unittest.TestCase):
    def test_examples_are_valid(self):
        for name in ("measurement_mag", "measurement_plasma", "measurement_simulated_mag"):
            with self.subTest(name):
                messages.validate_measurement(example(name))
        for name in ("forecast", "forecast_above_threshold", "forecast_simulated",
                     "forecast_insufficient_data", "forecast_kp_g1_v3", "forecast_kp_g1_v4"):
            with self.subTest(name):
                messages.validate_forecast(example(name))

    def test_other_json_values_are_rejected_with_value_error(self):
        for value in (None, 1, "mag", [], [example("measurement_mag")]):
            for validate in (messages.validate_measurement, messages.validate_forecast):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    validate(value)
        with self.assertRaises(ValueError):
            messages.validate_measurement({**example("measurement_mag"), "kind": ["mag"]})

    def test_features_match_the_training_contract(self):
        # kp-features-v2 (kp-g1-v1, removed in #50) stays readable for stored forecasts.
        self.assertEqual(messages.FORECAST_FEATURES["kp-features-v2"],
                         (messages.FEATURE_COUNTS, messages.FEATURE_VALUES))
        self.assertEqual(messages.BLOCK, kp.BLOCK)
        counts, values = messages.FORECAST_FEATURES[kp.FEATURE_VERSION_V3]
        self.assertEqual(tuple(values), kp.FEATURES_V3)
        self.assertEqual(set(counts), {*kp.COUNTS_V3, *kp.JOINT_COUNTS_V3})
        counts, values = messages.FORECAST_FEATURES[kp.FEATURE_VERSION_V4]
        self.assertEqual(tuple(values), kp.FEATURES_V4)
        self.assertEqual(set(counts), {*kp.COUNTS_V4, *kp.JOINT_COUNTS_V4})
        self.assertEqual(set(messages.FORECAST_FEATURES),
                         {"kp-features-v2", kp.FEATURE_VERSION_V3, kp.FEATURE_VERSION_V4})

    def test_v4_features_replace_only_the_maxima(self):
        self.assertEqual(kp.FEATURES_V4, ("newell_mean", "newell_last60_mean", "pressure_p95_npa",
                                          "doy_cos", "speed_p95_km_s", "ey_p95_mv_m", "ut_cos",
                                          "ey_mean_mv_m"))
        self.assertEqual(len(kp.TRAINING_COLUMNS_V4), len(kp.TRAINING_COLUMNS_V3))
        self.assertFalse(set(kp.PEAKS_V4) & set(kp.TRAINING_COLUMNS_V4))
        v3 = example("forecast_kp_g1_v3")
        v4 = {**v3, "feature_version": "kp-features-v4", "features": {
            kp.PEAKS_V4.get(name, name): value for name, value in v3["features"].items()}}
        messages.validate_forecast(v4)
        with self.assertRaises(ValueError):  # v3 names under the v4 version
            messages.validate_forecast({**v3, "feature_version": "kp-features-v4"})

    def test_features_follow_the_feature_version(self):
        v3 = example("forecast_kp_g1_v3")
        for change in (
            {"feature_version": "kp-features-v2"},  # v3 fields under the old version
            {"feature_version": "kp-features-v9"},
            {"features": {**v3["features"], "bz_gsm_mean_nt": 1.0}},
            {"features": {**v3["features"], "newell_minutes": 181}},
            {"features": {**v3["features"], "pressure_minutes": 60.0}},
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                messages.validate_forecast({**v3, **change})
        with self.assertRaises(ValueError):
            messages.validate_forecast({**example("forecast"), "feature_version": "kp-features-v3"})
        messages.validate_forecast({**v3, "features": {**v3["features"], "newell_mean": None}})

    def test_invalid_measurements_are_rejected(self):
        for change in (
            {"measurement_time_utc": "2026-12-07T22:56:00"},  # no UTC marker
            {"bz_gsm_nt": float("nan")},
            {"bz_gsm_nt": 10 ** 400},  # too large for a float
            {"by_gsm_nt": float("inf")},
            {"by_gsm_nt": "2.1"},
            {"speed_km_s": 400.0},  # a plasma value in a magnetic field message
            {"is_simulated": True},  # a real source marked as simulated
            {"run_id": "demo-storm-1"},
            {"event_id": "SOLAR1:mag:2026-12-07T22:55:00Z:live"},
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                messages.validate_measurement({**example("measurement_mag"), **change})

    def test_messages_written_before_by_was_added_stay_valid(self):
        old = {key: value for key, value in example("measurement_mag").items() if key != "by_gsm_nt"}
        messages.validate_measurement(old)
        messages.validate_measurement({**example("measurement_mag"), "by_gsm_nt": None})

    def test_by_belongs_only_to_magnetic_field_messages(self):
        with self.assertRaises(ValueError):
            messages.validate_measurement({**example("measurement_plasma"), "by_gsm_nt": 1.0})
        with self.assertRaises(ValueError):
            messages.validate_measurement({**example("measurement_mag"), "bz_gsm_nt": None, "extra": 1})
        incomplete = {key: value for key, value in example("measurement_mag").items() if key != "bz_gsm_nt"}
        with self.assertRaises(ValueError):
            messages.validate_measurement(incomplete)

    def test_a_missing_forecast_is_not_a_zero_probability(self):
        missing = example("forecast_insufficient_data")
        with self.assertRaises(ValueError):
            messages.validate_forecast({**missing, "probability_g1_plus": 0.0, "above_threshold": False})

    def test_invalid_forecasts_are_rejected(self):
        for change in (
            {"above_threshold": True},
            {"forecast_time_utc": "2026-12-08T01:00:00Z"},
            {"sources": ["simulator"]},
            {"sources": []},
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                messages.validate_forecast({**example("forecast"), **change})


class MeasurementFeatureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("Message contract test")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_measurement_messages_feed_the_shared_features(self):
        """Separate mag and plasma messages work with the training feature functions."""
        fields = ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3")
        rows = [(example(name)["measurement_time_utc"], *[example(name).get(field) for field in fields])
                for name in ("measurement_mag", "measurement_plasma")]
        table = self.spark.createDataFrame(
            rows, "measurement_time_utc STRING, " + ", ".join(f"{field} DOUBLE" for field in fields))
        table = table.withColumn("measurement_time_utc", F.to_timestamp("measurement_time_utc"))

        found = features_v4(table).collect()
        self.assertEqual([row.forecast_time_utc for row in found], [datetime(2026, 12, 8)])
        row = found[0]
        self.assertEqual((row.bz_minutes, row.plasma_minutes), (1, 1))
        # Mag (22:56) and plasma (22:55) are in different minutes: no Newell or Ey minute.
        self.assertEqual((row.newell_minutes, row.pressure_minutes), (0, 1))
        self.assertIsNone(row.newell_mean)
        self.assertEqual(row.speed_p95_km_s, 501.9)
        self.assertAlmostEqual(row.pressure_p95_npa, 1.6726e-6 * 0.79 * 501.9 ** 2)

if __name__ == "__main__":
    unittest.main()
