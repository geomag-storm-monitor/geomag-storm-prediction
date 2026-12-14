import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from ml.training import omni_sources as omni

FILL_ROW = [9999.99] * 46


def record(year, day, hour, minute, shift_s=600, bz=-5.0, speed=400.0, imf_sc=51, plasma_sc=51):
    row = list(FILL_ROW)
    row[:4] = [year, day, hour, minute]
    row[omni.IMF_SPACECRAFT], row[omni.PLASMA_SPACECRAFT] = imf_sc, plasma_sc
    row[omni.TIMESHIFT] = shift_s
    for name, (column, fill, _) in omni.FIELDS.items():
        row[column] = fill
    row[omni.FIELDS["bz_gsm_nt"][0]] = bz
    row[omni.FIELDS["speed_km_s"][0]] = speed
    return " ".join(str(value) for value in row)


def minute_of(year, month, day, hour, minute):
    return omni.epoch_minute(datetime(year, month, day, hour, minute, tzinfo=UTC))


class MeasuredTimeTest(unittest.TestCase):
    def test_shift_moves_the_record_centre_back(self):
        table = np.array([[float(v) for v in record(2024, 2, 1, 10, shift_s=600).split()]])
        minute, values = omni.measured_records(table)
        # Tag 2 Jan 01:10, centre 01:10:30, minus 10 min -> 01:00:30 -> minute 01:00.
        self.assertEqual(minute[0], minute_of(2024, 1, 2, 1, 0))
        self.assertEqual(values["bz_gsm_nt"][0], -5.0)
        self.assertTrue(np.isnan(values["density_cm3"][0]))

    def test_record_without_shift_has_no_minute(self):
        table = np.array([[float(v) for v in record(2024, 1, 0, 0, shift_s=omni.TIMESHIFT_FILL).split()]])
        minute, _ = omni.measured_records(table)
        self.assertTrue(np.isnan(minute[0]))

    def test_missing_spacecraft_becomes_nan(self):
        table = np.array([[float(v) for v in record(2024, 1, 0, 0, imf_sc=99).split()]])
        _, values = omni.measured_records(table)
        self.assertTrue(np.isnan(values["imf_spacecraft"][0]))
        self.assertEqual(values["plasma_spacecraft"][0], 51)


class GridTest(unittest.TestCase):
    def test_values_in_one_minute_are_averaged_and_codes_keep_the_smallest(self):
        minute = np.array([0.0, 0.0, 1.0, 2.0])
        values = {"bz": np.array([-3.0, -1.0, 1.0, np.nan]),
                  "imf_spacecraft": np.array([71.0, 51.0, 51.0, np.nan])}
        gridded, merged = omni.grid(minute, values, 0, 4)
        np.testing.assert_array_equal(gridded["bz"][:2], [-2.0, 1.0])
        self.assertTrue(np.isnan(gridded["bz"][2:]).all())
        self.assertEqual(gridded["imf_spacecraft"][0], 51.0)
        self.assertEqual(merged["bz"], 1)

    def test_running_median_removes_single_shift_jumps(self):
        shift = np.array([600.0, 600.0, 1500.0, 600.0, 600.0, np.nan])
        np.testing.assert_array_equal(omni.smoothed_shift(shift, window=3), [600.0] * 6)
        self.assertTrue(np.isnan(omni.smoothed_shift(np.array([np.nan, np.nan]), window=3)).all())

    def test_noisy_shift_keeps_consecutive_minutes_apart(self):
        rows = [record(2024, 1, 1, m, shift_s=600 + (90 if m % 2 else -90)) for m in range(10)]
        table = np.array([[float(v) for v in row.split()] for row in rows])
        minute, _ = omni.measured_records(table)
        # With the raw shift, odd and even records would collide; the median keeps one per minute.
        self.assertEqual(len(np.unique(minute)), 10)

    def test_records_outside_the_grid_are_ignored(self):
        gridded, _ = omni.grid(np.array([-1.0, 5.0, np.nan]), {"bz": np.array([1.0, 2.0, 3.0])}, 0, 5)
        self.assertTrue(np.isnan(gridded["bz"]).all())


class CacheTest(unittest.TestCase):
    def test_build_and_load_across_a_year_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            raw, cache = Path(directory) / "raw", Path(directory) / "cache"
            raw.mkdir()
            # 2024 is a leap year: day 366 is 31 Dec. Both records share the 5 min shift, so the
            # running median leaves it unchanged.
            (raw / "omni_min2024.asc").write_text(
                "\n".join([record(2024, 1, 5, 4, shift_s=300, bz=-2.0, speed=99999.9),
                           record(2024, 366, 23, 50, shift_s=300, bz=-1.0)]), encoding="ascii")
            # Arrives 1 Jan 2025 00:20 with a 30 min shift: measured 31 Dec 2024 23:50.
            (raw / "omni_min2025.asc").write_text(
                record(2025, 1, 0, 20, shift_s=1800, bz=-1.0, speed=500.0), encoding="ascii")
            provenance = omni.build_cache(raw, cache, 2024, 2025)

            loaded = omni.load_minutes(cache, datetime(2024, 12, 31, 23, 40, tzinfo=UTC),
                                       datetime(2025, 1, 1, 0, 10, tzinfo=UTC), ["bz_gsm_nt", "speed_km_s"])
            self.assertEqual(len(loaded["bz_gsm_nt"]), 30)
            # 23:50 tag minus 5 min -> 23:45; the 2025 record lands at 23:50.
            self.assertEqual(loaded["bz_gsm_nt"][5], -1.0)
            self.assertEqual(loaded["bz_gsm_nt"][10], -1.0)
            self.assertEqual(loaded["speed_km_s"][10], 500.0)
            self.assertEqual(loaded["speed_km_s"][5], 400.0)

            # Tag 05:04, centre 05:04:30, minus 5 min -> 04:59.
            early = omni.load_minutes(cache, datetime(2024, 1, 1, 4, 59, tzinfo=UTC),
                                      datetime(2024, 1, 1, 5, 1, tzinfo=UTC), ["bz_gsm_nt", "speed_km_s"])
            np.testing.assert_array_equal(early["bz_gsm_nt"], [-2.0, np.nan])
            self.assertTrue(np.isnan(early["speed_km_s"]).all())

            self.assertEqual(set(provenance["years"]), {2024, 2025})
            stored = json.loads((cache / "provenance.json").read_text(encoding="utf-8"))
            self.assertIn("omni_min2024.asc", stored["files"])

    def test_missing_input_file_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                omni.build_cache(Path(directory), Path(directory) / "cache", 2024, 2024)

    def test_trailing_and_record_shifts_use_no_later_record(self):
        shift = np.array([600.0, 600.0, 600.0, 1200.0, 1200.0, 1200.0])
        # A later jump changes the centred median of earlier records, never the trailing one.
        centred = omni.smoothed_shift(shift, window=3, method="centered")
        trailing = omni.smoothed_shift(shift, window=3, method="trailing")
        self.assertEqual(centred[2], 600.0)
        np.testing.assert_array_equal(trailing, [600.0, 600.0, 600.0, 600.0, 1200.0, 1200.0])
        for k in range(len(shift)):
            changed = shift.copy()
            changed[k + 1:] = 99.0  # any later record
            self.assertEqual(omni.smoothed_shift(changed, window=3, method="trailing")[k], trailing[k])
        np.testing.assert_array_equal(omni.smoothed_shift(shift, method="record"), shift)
        with self.assertRaises(ValueError):
            omni.smoothed_shift(shift, method="ahead")

    def test_the_test_period_needs_an_explicit_request(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                omni.build_cache(Path(directory), Path(directory) / "cache", 2025, 2026)
            # With the request it goes on, here to the missing-file check.
            with self.assertRaises(FileNotFoundError):
                omni.build_cache(Path(directory), Path(directory) / "cache", 2025, 2026, test_period=True)


if __name__ == "__main__":
    unittest.main()
