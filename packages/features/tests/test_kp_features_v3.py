"""Tests of the kp-features-v3 Spark functions on hand-made measurements."""

import math
import unittest
from datetime import datetime, timedelta, timezone

from pyspark.sql import SparkSession, functions as F

from packages.contracts.src.kp import COUNTS_V3, FEATURES_V3, JOINT_COUNTS_V3
from packages.features.src.kp import add_calendar, features_v3

T = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)  # a forecast time on the 3-hour grid
KEY = "2026-03-01T12:00Z"
SCHEMA = ("measurement_time_utc TIMESTAMP, bz_gsm_nt DOUBLE, by_gsm_nt DOUBLE, "
          "speed_km_s DOUBLE, density_cm3 DOUBLE")


def mag(minutes_before, bz, by=0.0):
    """A magnetic field message measured minutes_before the forecast time T."""
    return (T - timedelta(minutes=minutes_before), bz, by, None, None)


def plasma(minutes_before, speed, density=5.0):
    return (T - timedelta(minutes=minutes_before), None, None, speed, density)


class FeaturesV3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("kp-features-v3 test")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def blocks(self, rows):
        """Features by forecast time. PySpark returns times in local time, so the key is
        written in Spark, whose session is in UTC."""
        frame = self.spark.createDataFrame(rows, SCHEMA)
        result = features_v3(frame).withColumn(
            "forecast_time_utc", F.date_format("forecast_time_utc", "yyyy-MM-dd'T'HH:mm'Z'"))
        return {row.forecast_time_utc: row.asDict() for row in result.collect()}

    def test_columns_follow_the_contract_order(self):
        result = features_v3(self.spark.createDataFrame([mag(5, 1.0)], SCHEMA))
        self.assertEqual(result.columns, ["forecast_time_utc", *FEATURES_V3, *COUNTS_V3, *JOINT_COUNTS_V3])

    def test_values_of_one_minute(self):
        # Bz -5 nT, By 0: theta = pi, so sin(theta / 2) = 1 and BT = 5 nT.
        block = self.blocks([mag(10, -5.0), plasma(10, 500.0, 10.0)])[KEY]
        self.assertAlmostEqual(block["ey_mean_mv_m"], 2.5)
        self.assertAlmostEqual(block["ey_max_mv_m"], 2.5)
        self.assertAlmostEqual(block["newell_mean"], 500 ** (4 / 3) * 5 ** (2 / 3))
        self.assertAlmostEqual(block["newell_last60_mean"], block["newell_mean"])
        self.assertAlmostEqual(block["pressure_max_npa"], 1.6726e-6 * 10 * 500 ** 2)
        self.assertEqual(block["speed_max_km_s"], 500.0)
        self.assertEqual((block["bz_minutes"], block["plasma_minutes"]), (1, 1))
        self.assertEqual((block["newell_minutes"], block["pressure_minutes"]), (1, 1))

    def test_northward_field_gives_no_ey(self):
        block = self.blocks([mag(10, 4.0, 3.0), plasma(10, 400.0)])[KEY]
        self.assertEqual(block["ey_max_mv_m"], 0.0)
        self.assertGreater(block["newell_mean"], 0.0)  # By still couples

    def test_window_boundaries(self):
        rows = [mag(180, -1.0), plasma(180, 400.0),  # first minute of [T - 3 h, T)
                mag(0, -9.0), plasma(0, 900.0)]      # T itself starts the next window
        found = self.blocks(rows)
        self.assertEqual(found[KEY]["speed_max_km_s"], 400.0)
        self.assertEqual(found[KEY]["bz_minutes"], 1)
        self.assertEqual(found["2026-03-01T15:00Z"]["speed_max_km_s"], 900.0)

    def test_last_60_minutes(self):
        rows = [mag(61, -10.0), plasma(61, 400.0),  # before [T - 60 min, T)
                mag(60, -2.0), plasma(60, 400.0)]   # its first minute
        block = self.blocks(rows)[KEY]
        recent = 400 ** (4 / 3) * 2 ** (2 / 3)
        self.assertAlmostEqual(block["newell_last60_mean"], recent)
        self.assertAlmostEqual(block["newell_mean"], (400 ** (4 / 3) * 10 ** (2 / 3) + recent) / 2)

    def test_values_need_all_their_inputs(self):
        rows = [mag(30, -5.0), mag(20, -5.0, None),  # By missing, as in an old message
                plasma(20, 400.0), plasma(10, 450.0, None)]
        block = self.blocks(rows)[KEY]
        self.assertEqual((block["bz_minutes"], block["plasma_minutes"]), (2, 2))
        # Joint minutes: none with Bz, By and speed; one (20) with density and speed.
        self.assertEqual((block["newell_minutes"], block["pressure_minutes"]), (0, 1))
        # Ey only at minute 20 (Bz and speed); minute 30 has no plasma, minute 10 no Bz.
        self.assertAlmostEqual(block["ey_mean_mv_m"], 2.0)
        # Newell needs By, missing at minute 20: no minute has all inputs.
        self.assertIsNone(block["newell_mean"])
        # Pressure needs density, missing at minute 10.
        self.assertAlmostEqual(block["pressure_max_npa"], 1.6726e-6 * 5 * 400 ** 2)
        self.assertEqual(block["speed_max_km_s"], 450.0)

    def test_a_window_with_only_the_field_has_no_plasma_values(self):
        block = self.blocks([mag(30, -5.0)])[KEY]
        self.assertEqual((block["bz_minutes"], block["plasma_minutes"]), (1, 0))
        for name in ("ey_mean_mv_m", "newell_mean", "pressure_max_npa", "speed_max_km_s"):
            self.assertIsNone(block[name])

    def test_disagreeing_sources_leave_the_minute_empty(self):
        rows = [mag(30, -5.0), mag(30, -6.0), mag(20, -1.0), mag(20, -1.0), plasma(30, 400.0)]
        block = self.blocks(rows)[KEY]
        self.assertEqual(block["bz_minutes"], 1)  # minute 30 disagrees, minute 20 agrees
        self.assertIsNone(block["ey_mean_mv_m"])  # minute 30 has speed but no Bz

    def test_a_window_does_not_depend_on_other_windows(self):
        inside = [mag(m, -3.0 + m / 60, 1.0) for m in range(1, 181, 7)] + \
                 [plasma(m, 380.0 + m, 4.0) for m in range(1, 181, 5)]
        outside = [mag(m, -20.0) for m in (181, 200, -1, -50)] + [plasma(m, 999.0) for m in (181, -1)]
        self.assertEqual(self.blocks(inside)[KEY], self.blocks(inside + outside)[KEY])

    def test_calendar_of_the_forecast_time(self):
        times = [datetime(2026, 1, 1, 0, tzinfo=timezone.utc), datetime(2026, 7, 2, 12, tzinfo=timezone.utc)]
        frame = self.spark.createDataFrame([(t,) for t in times], "forecast_time_utc TIMESTAMP")
        rows = add_calendar(frame).orderBy("forecast_time_utc").collect()  # values, not times
        self.assertAlmostEqual(rows[0]["doy_cos"], math.cos(2 * math.pi / 365.25))
        self.assertAlmostEqual(rows[0]["ut_cos"], 1.0)
        self.assertAlmostEqual(rows[1]["doy_cos"], math.cos(2 * math.pi * 183 / 365.25))
        self.assertAlmostEqual(rows[1]["ut_cos"], -1.0)

    def test_calendar_refuses_a_session_outside_utc(self):
        frame = self.spark.createDataFrame([(T,)], "forecast_time_utc TIMESTAMP")
        self.spark.conf.set("spark.sql.session.timeZone", "Europe/Warsaw")
        try:
            with self.assertRaises(ValueError):
                add_calendar(frame)
        finally:
            self.spark.conf.set("spark.sql.session.timeZone", "UTC")


if __name__ == "__main__":
    unittest.main()
