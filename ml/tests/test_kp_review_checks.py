"""Tests of the review checks: joint minutes per block and the 2026 guard."""

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

import numpy as np

from ml.evaluation import kp_review_checks as checks
from ml.training.omni_sources import epoch_minute


def write_cache(folder, year, values):
    size = (datetime(year + 1, 1, 1, tzinfo=UTC) - datetime(year, 1, 1, tzinfo=UTC)).days * 1440
    arrays = {name: np.full(size, np.nan, np.float32)
              for name in ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3")}
    for name, (start, stop) in values.items():
        arrays[name][start:stop] = 1.0
    np.savez_compressed(folder / f"omni_1min_{year}.npz",
                        start_minute=epoch_minute(datetime(year, 1, 1, tzinfo=UTC)), **arrays)


class ReviewChecksTest(unittest.TestCase):
    def test_joint_minutes_need_every_input_in_the_same_minute(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            # First block: Bz and By in minutes 0-99, speed in 50-179, density in 150-179.
            write_cache(folder, 2024, {"bz_gsm_nt": (0, 100), "by_gsm_nt": (0, 100),
                                       "speed_km_s": (50, 180), "density_cm3": (150, 180)})
            with mock.patch.object(checks, "FIRST_YEAR", 2024), mock.patch.object(checks, "LAST_YEAR", 2024):
                blocks = checks.block_minutes(folder)
        first = blocks.iloc[0]
        self.assertEqual(str(first["forecast_time_utc"]), "2024-01-01 03:00:00+00:00")
        self.assertEqual((first["bz_minutes"], first["speed_minutes"]), (100, 130))
        self.assertEqual((first["newell_minutes"], first["ey_minutes"], first["pressure_minutes"]), (50, 50, 30))
        self.assertEqual(len(blocks), 366 * 8)

    def test_a_cache_with_2026_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "provenance.json").write_text(json.dumps({"includes_test_period": True}))
            with self.assertRaises(ValueError):
                checks.check_cache(folder)


if __name__ == "__main__":
    unittest.main()
