"""Tests of the kp-training-v3 table on a tiny made-up OMNI cache and GFZ file."""

import json
import math
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession

from ml.training import build_kp_table_v3 as table_v3
from ml.training.omni_sources import epoch_minute
from packages.contracts.src.kp import TRAINING_COLUMNS_V3, TRAINING_COLUMNS_V4

DAY = 24 * 60


def write_cache(folder):
    """One day of 2024 minutes: block 00-03 complete, block 03-06 without By, then nothing."""
    values = {name: np.full(DAY, np.nan, np.float32)
              for name in ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3")}
    for name, value in (("bz_gsm_nt", -5.0), ("by_gsm_nt", 0.0), ("speed_km_s", 500.0), ("density_cm3", 10.0)):
        values[name][:360] = value
    values["by_gsm_nt"][180:360] = np.nan
    values["bz_gsm_nt"][100] = np.nan  # one gap
    np.savez_compressed(folder / "omni_1min_2024.npz",
                        start_minute=epoch_minute(datetime(2024, 1, 1, tzinfo=UTC)), **values)
    (folder / "provenance.json").write_text(json.dumps({
        "time_basis": "test", "shift_method": "trailing", "includes_test_period": False,
        "files": {"omni_min2024.asc": "0"}}), encoding="utf-8")


def write_kp(folder):
    # WDC: YYMMDD, then from column 12 eight 2-digit Kp codes (tenths: 0, 3 or 7).
    codes = "".join(f"{code:02d}" for code in (10, 47, 43, 50, 0, 0, 0, 0))
    (folder / "Kp_def2024.wdc").write_text(f"240101{' ' * 6}{codes}{' ' * 12}\n", encoding="ascii")


class TableV3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("kp-training-v3 test")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .getOrCreate())
        cls.folder = TemporaryDirectory()
        root = Path(cls.folder.name)
        (root / "cache").mkdir()
        (root / "kp").mkdir()
        write_cache(root / "cache")
        write_kp(root / "kp")
        cls.report = table_v3.build(cls.spark, root / "cache", root / "kp", root / "table", 2024, 2024)
        cls.frame = pd.read_parquet(root / "table" / "training.parquet")
        cls.rows = cls.frame.set_index("forecast_time_utc")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()
        cls.folder.cleanup()

    def row(self, hour, day=1):
        return self.rows.loc[pd.Timestamp(datetime(2024, 1, day, hour, tzinfo=UTC))]

    def test_every_block_of_the_year_has_one_row(self):
        self.assertEqual(list(self.frame.columns), list(TRAINING_COLUMNS_V3))
        self.assertEqual(len(self.frame), 366 * 8 - 1)  # 2024 is a leap year; t = 1 Jan 00:00 is out
        self.assertEqual(self.frame["forecast_time_utc"].iloc[0], pd.Timestamp("2024-01-01T03:00Z"))
        self.assertEqual(self.frame["forecast_time_utc"].iloc[-1], pd.Timestamp("2024-12-31T21:00Z"))
        self.assertTrue(self.frame["forecast_time_utc"].is_monotonic_increasing)

    def test_features_of_a_complete_block(self):
        row = self.row(3)
        self.assertEqual((row["bz_minutes"], row["plasma_minutes"]), (179, 180))
        self.assertAlmostEqual(row["ey_mean_mv_m"], 2.5)
        self.assertAlmostEqual(row["newell_mean"], 500 ** (4 / 3) * 5 ** (2 / 3), places=6)
        self.assertAlmostEqual(row["pressure_max_npa"], 1.6726e-6 * 10 * 500 ** 2)
        self.assertAlmostEqual(row["ut_cos"], math.cos(2 * math.pi * 3 / 24))
        self.assertAlmostEqual(row["doy_cos"], math.cos(2 * math.pi / 365.25))

    def test_a_block_without_by_has_no_newell(self):
        row = self.row(6)
        self.assertEqual((row["bz_minutes"], row["plasma_minutes"]), (180, 180))
        self.assertEqual((row["newell_minutes"], row["pressure_minutes"]), (0, 180))
        self.assertTrue(math.isnan(row["newell_mean"]))
        self.assertAlmostEqual(row["ey_max_mv_m"], 2.5)

    def test_a_block_without_data_keeps_its_calendar(self):
        row = self.row(9)
        self.assertEqual((row["bz_minutes"], row["plasma_minutes"]), (0, 0))
        self.assertEqual((row["newell_minutes"], row["pressure_minutes"]), (0, 0))
        self.assertTrue(math.isnan(row["speed_max_km_s"]))
        self.assertAlmostEqual(row["ut_cos"], math.cos(2 * math.pi * 9 / 24))

    def test_labels_are_kp_of_the_next_block(self):
        # t = 03:00 forecasts [03:00, 06:00): code 47 is 5- (14 thirds), G1+.
        self.assertEqual((self.row(3)["kp_thirds"], self.row(3)["label_g1_plus"]), (14, 1))
        self.assertEqual((self.row(6)["kp_thirds"], self.row(6)["label_g1_plus"]), (13, 0))
        self.assertEqual((self.row(9)["kp_thirds"], self.row(9)["label_g1_plus"]), (15, 1))
        self.assertTrue(pd.isna(self.row(3, day=2)["kp_thirds"]))  # no GFZ record that day

    def test_provenance(self):
        quality = self.report["quality"]
        self.assertEqual(quality["g1_plus_rows"], 2)
        self.assertEqual(quality["rows_with_60_bz_and_plasma_minutes"], 2)
        self.assertEqual(quality["rows_with_60_newell_and_pressure_minutes"], 1)  # block 6 has no By
        self.assertEqual(quality["rows_with_bz_but_no_newell"], 1)
        self.assertEqual(self.report["feature_version"], "kp-features-v3")
        self.assertIn("Kp_def2024.wdc", self.report["inputs"]["gfz_kp"])
        self.assertTrue(self.frame["is_simulated"].eq(False).all())

    def test_the_test_period_is_refused(self):
        with self.assertRaises(ValueError):
            table_v3.forecast_period(2024, 2026)

    def test_a_cache_with_another_shift_or_2026_is_refused(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for provenance in ({"time_basis": "old"},  # built before the shift methods: centred
                               {"shift_method": "centered"},
                               {"shift_method": "trailing", "includes_test_period": True}):
                (folder / "provenance.json").write_text(json.dumps(provenance), encoding="utf-8")
                with self.subTest(provenance=provenance), self.assertRaises(ValueError):
                    table_v3.check_cache(folder)


class TableV4Test(unittest.TestCase):
    """kp-training-v4 from the same minutes, with one speed spike in the complete block."""

    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("kp-training-v4 test")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .getOrCreate())
        cls.folder = TemporaryDirectory()
        root = Path(cls.folder.name)
        (root / "cache").mkdir()
        (root / "kp").mkdir()
        write_cache(root / "cache")
        with np.load(root / "cache" / "omni_1min_2024.npz") as data:
            values = {name: data[name].copy() for name in data.files}
        values["speed_km_s"][50] = 1000.0  # one minute of block 00-03
        np.savez_compressed(root / "cache" / "omni_1min_2024.npz", **values)
        write_kp(root / "kp")
        cls.v3 = table_v3.build(cls.spark, root / "cache", root / "kp", root / "v3", 2024, 2024)
        cls.v4 = table_v3.build(cls.spark, root / "cache", root / "kp", root / "v4", 2024, 2024, "kp-features-v4")
        cls.frames = {name: pd.read_parquet(root / name / "training.parquet").set_index("forecast_time_utc")
                      for name in ("v3", "v4")}

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()
        cls.folder.cleanup()

    def test_schema_and_provenance(self):
        frame = self.frames["v4"].reset_index()
        self.assertEqual(list(frame.columns), list(TRAINING_COLUMNS_V4))
        self.assertEqual((self.v4["schema_version"], self.v4["feature_version"]), ("kp-training-v4", "kp-features-v4"))
        self.assertTrue(frame["feature_version"].eq("kp-features-v4").all())
        self.assertEqual(self.v4["quality"], self.v3["quality"])  # same blocks, counts and labels

    def test_the_spike_lifts_only_the_maximum(self):
        t = pd.Timestamp("2024-01-01T03:00Z")
        v3, v4 = self.frames["v3"].loc[t], self.frames["v4"].loc[t]
        self.assertEqual(v3["speed_max_km_s"], 1000.0)
        self.assertEqual(v4["speed_p95_km_s"], 500.0)
        self.assertAlmostEqual(v4["ey_p95_mv_m"], 2.5)
        self.assertAlmostEqual(v4["pressure_p95_npa"], 1.6726e-6 * 10 * 500 ** 2)
        for name in ("newell_mean", "newell_last60_mean", "ey_mean_mv_m", "doy_cos", "ut_cos",
                     "bz_minutes", "plasma_minutes", "newell_minutes", "pressure_minutes", "kp_thirds"):
            self.assertEqual(v4[name], v3[name], name)


if __name__ == "__main__":
    unittest.main()
