"""Tests of the kp-features-v4 Spark functions on hand-made measurements."""

import unittest
from datetime import datetime, timedelta, timezone

import numpy as np
from pyspark.sql import SparkSession, functions as F

from packages.contracts.src.kp import (
    COUNTS_V4, FEATURES_V3, FEATURES_V4, JOINT_COUNTS_V4, PEAKS_V4, PERCENTILE_V4,
)
from packages.features.src.kp import features_v3, features_v4

T = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)  # a forecast time on the 3-hour grid
KEY = "2026-03-01T12:00Z"
SCHEMA = ("measurement_time_utc TIMESTAMP, bz_gsm_nt DOUBLE, by_gsm_nt DOUBLE, "
          "speed_km_s DOUBLE, density_cm3 DOUBLE")


def mag(minutes_before, bz, by=0.0):
    """A magnetic field message measured minutes_before the forecast time T."""
    return (T - timedelta(minutes=minutes_before), bz, by, None, None)


def plasma(minutes_before, speed, density=5.0):
    return (T - timedelta(minutes=minutes_before), None, None, speed, density)


def quiet_with(speeds):
    """Bz -2 nT every minute of [T - 3 h, T) and the given speed per minute (1 = last minute)."""
    return [mag(m, -2.0) for m in range(1, 181)] + [plasma(m, v) for m, v in speeds.items()]


class FeaturesV4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("kp-features-v4 test")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def blocks(self, rows, features=features_v4):
        """Features by forecast time, keyed in Spark, whose session is in UTC."""
        frame = self.spark.createDataFrame(rows, SCHEMA)
        result = features(frame).withColumn(
            "forecast_time_utc", F.date_format("forecast_time_utc", "yyyy-MM-dd'T'HH:mm'Z'"))
        return {row.forecast_time_utc: row.asDict() for row in result.collect()}

    def test_columns_follow_the_contract_order(self):
        result = features_v4(self.spark.createDataFrame([mag(5, 1.0)], SCHEMA))
        self.assertEqual(result.columns, ["forecast_time_utc", *FEATURES_V4, *COUNTS_V4, *JOINT_COUNTS_V4])

    def test_a_single_spike_does_not_raise_the_percentile(self):
        speeds = {m: 450.0 for m in range(1, 181)}
        speeds[90] = 900.0  # one SWiPS minute far from its neighbours
        block = self.blocks(quiet_with(speeds))[KEY]
        self.assertEqual(block["speed_p95_km_s"], 450.0)
        self.assertAlmostEqual(block["ey_p95_mv_m"], 450 * 2 * 1e-3)
        self.assertAlmostEqual(block["pressure_p95_npa"], 1.6726e-6 * 5 * 450 ** 2)
        v3 = self.blocks(quiet_with(speeds), features_v3)[KEY]
        self.assertEqual(v3["speed_max_km_s"], 900.0)  # what kp-features-v3 sees

    def test_a_held_level_raises_the_percentile(self):
        # A shock 20 minutes before T: 600 km/s for the last 20 of 180 minutes (11%).
        speeds = {m: (600.0 if m <= 20 else 400.0) for m in range(1, 181)}
        self.assertEqual(self.blocks(quiet_with(speeds))[KEY]["speed_p95_km_s"], 600.0)

    def test_the_percentile_matches_numpy_linear(self):
        speeds = {m: 380.0 + (m * 37) % 101 + (300.0 if m in (7, 8, 150) else 0.0)
                  for m in range(1, 181, 2)}  # 90 minutes, gaps between them
        rows = [mag(m, -1.0 - (m % 7), 0.5) for m in range(1, 181)] + \
               [plasma(m, v, 3.0 + m % 5) for m, v in speeds.items()]
        block = self.blocks(rows)[KEY]
        minutes = sorted(speeds)
        v = np.array([speeds[m] for m in minutes])
        bs = np.array([1.0 + (m % 7) for m in minutes])
        n = np.array([3.0 + m % 5 for m in minutes])
        q = 100 * PERCENTILE_V4
        self.assertAlmostEqual(block["speed_p95_km_s"], np.percentile(v, q, method="linear"))
        self.assertAlmostEqual(block["ey_p95_mv_m"], np.percentile(v * bs * 1e-3, q, method="linear"))
        self.assertAlmostEqual(block["pressure_p95_npa"],
                               np.percentile(1.6726e-6 * n * v ** 2, q, method="linear"))

    def test_other_features_and_counts_equal_v3(self):
        rows = [mag(m, -3.0 + m / 60, 1.0) for m in range(1, 181, 3)] + \
               [plasma(m, 380.0 + m, 4.0) for m in range(1, 181, 4)] + [plasma(2, 800.0, None)]
        v3, v4 = self.blocks(rows, features_v3)[KEY], self.blocks(rows)[KEY]
        for name in FEATURES_V3:
            if name not in PEAKS_V4:
                self.assertEqual(v4[name], v3[name], name)
        for name in (*COUNTS_V4, *JOINT_COUNTS_V4):
            self.assertEqual(v4[name], v3[name], name)

    def test_window_boundaries(self):
        rows = [mag(180, -1.0), plasma(180, 400.0),  # first minute of [T - 3 h, T)
                mag(0, -9.0), plasma(0, 900.0)]      # T itself starts the next window
        found = self.blocks(rows)
        self.assertEqual(found[KEY]["speed_p95_km_s"], 400.0)
        self.assertEqual(found["2026-03-01T15:00Z"]["speed_p95_km_s"], 900.0)

    def test_values_need_all_their_inputs(self):
        rows = [mag(30, -5.0), plasma(30, 400.0), plasma(10, 450.0, None)]  # no Bz at minute 10
        block = self.blocks(rows)[KEY]
        self.assertAlmostEqual(block["ey_p95_mv_m"], 2.0)  # only minute 30 has Ey
        self.assertAlmostEqual(block["pressure_p95_npa"], 1.6726e-6 * 5 * 400 ** 2)  # no density at 10
        self.assertAlmostEqual(block["speed_p95_km_s"], 400 + 0.95 * 50)  # two speeds, interpolated

    def test_a_window_with_only_the_field_has_no_plasma_values(self):
        block = self.blocks([mag(30, -5.0)])[KEY]
        for name in PEAKS_V4.values():
            self.assertIsNone(block[name])

    def test_disagreeing_sources_leave_the_minute_empty(self):
        rows = [plasma(30, 400.0), plasma(30, 900.0), plasma(20, 410.0), plasma(20, 410.0)]
        block = self.blocks(rows)[KEY]
        self.assertEqual(block["speed_p95_km_s"], 410.0)  # minute 30 disagrees
        self.assertEqual(block["plasma_minutes"], 1)

    def test_a_window_does_not_depend_on_other_windows(self):
        inside = [mag(m, -3.0 + m / 60, 1.0) for m in range(1, 181, 7)] + \
                 [plasma(m, 380.0 + m, 4.0) for m in range(1, 181, 5)]
        outside = [mag(m, -20.0) for m in (181, 200, -1, -50)] + [plasma(m, 999.0) for m in (181, -1)]
        self.assertEqual(self.blocks(inside)[KEY], self.blocks(inside + outside)[KEY])


if __name__ == "__main__":
    unittest.main()
