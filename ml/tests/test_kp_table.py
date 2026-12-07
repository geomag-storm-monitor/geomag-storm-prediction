import os
import unittest
from datetime import UTC, datetime

from pyspark.sql import SparkSession

from ml.training.build_kp_table import assemble_table, forecast_bounds
from ml.training.kp_sources import wdc_kp_thirds
from packages.features.src.kp import summarize_bz


class SourceContractTest(unittest.TestCase):
    def test_wdc_rounding_and_missing(self):
        self.assertEqual([wdc_kp_thirds(k) for k in (-1, 0, 7, 43, 47, 50, 90)],
                         [None, 0, 2, 13, 14, 15, 27])
        with self.assertRaises(ValueError):
            wdc_kp_thirds(49)

    def test_forecast_bounds_require_utc_block_boundaries(self):
        with self.assertRaisesRegex(ValueError, "aligned"):
            forecast_bounds({
                "forecast_start_utc": "2024-05-09T01:00:00Z",
                "forecast_end_utc": "2024-05-09T03:00:00Z",
            })


class SparkTrainingTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (
            SparkSession.builder.appName("Test Kp table")
            .master(os.environ.get("SPARK_TEST_MASTER", "local[2]"))
            .config("spark.sql.session.timeZone", "UTC")
            .config("spark.sql.shuffle.partitions", "2")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_extended_bz_features_observe_exclusive_end_and_recent_hour(self):
        observations = self.spark.sql("""
            SELECT * FROM VALUES
                (TIMESTAMP '2024-05-08 21:00:00', -7D),
                (TIMESTAMP '2024-05-08 22:59:00', -5D),
                (TIMESTAMP '2024-05-08 23:00:00',  3D),
                (TIMESTAMP '2024-05-08 23:59:00', -1D),
                (TIMESTAMP '2024-05-08 23:59:00', -1D),
                (TIMESTAMP '2024-05-09 00:00:00', -9D)
            AS inputs(measurement_time_utc, bz_gsm_nt)
        """)
        previous, following = summarize_bz(observations).orderBy("forecast_time_utc").collect()
        self.assertEqual((previous.bz_min_nt, previous.bz_negative_minutes), (-7.0, 3))
        self.assertEqual((previous.bz_recent_60_mean_nt, previous.bz_recent_60_minutes), (1.0, 2))
        self.assertEqual(previous.bz_verified_minutes, 4)
        self.assertEqual(following.bz_min_nt, -9.0)
        self.assertIsNone(following.bz_recent_60_mean_nt)

    def test_boundaries_duplicates_and_missing_values(self):
        measurements = self.spark.sql("""
            SELECT * FROM VALUES
                (TIMESTAMP '2024-05-08 20:59:00', 100D, 100D, 100D),
                (TIMESTAMP '2024-05-08 21:00:00',   2D, NULL, 1D),
                (TIMESTAMP '2024-05-08 21:00:00',   2D, NULL, 1D),
                (TIMESTAMP '2024-05-08 23:59:00',   4D, 500D, NULL),
                (TIMESTAMP '2024-05-09 00:00:00',   8D, NULL, 2D),
                (TIMESTAMP '2024-05-09 00:00:00',  10D, NULL, 2D)
            AS inputs(measurement_time_utc, bz_gsm_nt, speed_km_s, density_cm3)
        """)
        labels = self.spark.sql("""
            SELECT * FROM VALUES
                (TIMESTAMP '2024-05-09 00:00:00', 13),
                (TIMESTAMP '2024-05-09 03:00:00', 14),
                (TIMESTAMP '2024-05-09 06:00:00', 15)
            AS labels(forecast_time_utc, kp_thirds)
        """)
        start = datetime(2024, 5, 9, tzinfo=UTC)
        end = datetime(2024, 5, 9, 12, tzinfo=UTC)
        rows = assemble_table(self.spark, measurements, labels, start, end).orderBy(
            "forecast_time_utc"
        ).collect()
        first, second, empty, unlabeled = rows
        self.assertEqual([row.label_g1_plus for row in rows], [0, 1, 1, None])
        self.assertEqual((first.bz_gsm_mean_nt, first.bz_minutes), (3.0, 2))
        self.assertEqual((first.speed_mean_km_s, first.speed_minutes), (500.0, 1))
        self.assertEqual((first.density_mean_cm3, first.density_minutes), (1.0, 1))
        self.assertEqual((second.bz_gsm_nt_conflicts, second.bz_minutes), (1, 0))
        self.assertIsNone(second.bz_gsm_mean_nt)
        self.assertEqual((second.density_mean_cm3, second.density_minutes), (2.0, 1))
        self.assertIsNone(empty.speed_mean_km_s)
        self.assertEqual(empty.speed_minutes, 0)
        self.assertIsNone(unlabeled.kp_thirds)
        self.assertFalse(unlabeled.is_simulated)


if __name__ == "__main__":
    unittest.main()
