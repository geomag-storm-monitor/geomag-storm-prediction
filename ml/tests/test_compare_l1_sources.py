import gzip
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import netCDF4
import numpy as np

from ml.evaluation import compare_l1_sources as l1
from ml.evaluation import compare_wind_sources as wind
from ml.tests.test_compare_wind_sources import omni_row

START = datetime(2026, 6, 1, tzinfo=UTC)
END = START + timedelta(hours=2)


def solar1_microseconds(when):
    return (when - l1.SOLAR1_EPOCH).total_seconds() * 1e6


def write_swips_l3(path, minutes, speed, density, temperature):
    raw = path.with_suffix("")
    with netCDF4.Dataset(raw, "w") as dataset:
        dataset.createDimension("time", len(minutes))
        time = dataset.createVariable("time_utc", "f8", ("time",))
        time.units = "microseconds since 1958-01-01T00:00:00, corrected for leap seconds"
        time[:] = [solar1_microseconds(START + timedelta(minutes=m, seconds=30)) for m in minutes]
        for name, values in (("speed_proton", speed), ("n_proton", density), ("T_proton", temperature)):
            dataset.createVariable(name, "f4", ("time",))[:] = values
    path.write_bytes(gzip.compress(raw.read_bytes()))


def write_solar1_mag(path, bad_second=None):
    with netCDF4.Dataset(path, "w") as dataset:
        dataset.createDimension("time_min", 3)
        dataset.createDimension("time_sec", 180)
        dataset.createDimension("comp", 3)
        units = "Microseconds since 1958-01-01T00:00:00, corrected for leap seconds"
        time_min = dataset.createVariable("time_min", "f8", ("time_min",))
        time_min.units = units
        time_min[:] = [solar1_microseconds(START + timedelta(minutes=m)) for m in range(3)]
        time_sec = dataset.createVariable("time_sec", "f8", ("time_sec",))
        time_sec.units = units
        time_sec[:] = [solar1_microseconds(START + timedelta(seconds=s)) for s in range(180)]
        field = dataset.createVariable("b_gsm_min", "f4", ("time_min", "comp"), fill_value=-9999.0)
        field.units = "nT"
        field[:] = [[1.0, 2.0, -2.0], [3.0, 0.0, -4.0], [0.0, 0.0, 0.0]]
        summary = np.zeros(180, dtype=np.uint8)
        if bad_second is not None:
            summary[bad_second] = 2
        dataset.createVariable("flags_summary", "u1", ("time_sec",))[:] = summary


class HelperTest(unittest.TestCase):
    def test_minute_means_average_and_ignore_outside_samples(self):
        means = l1.minute_means(np.array([0, 0, 1, 5, -1]), np.array([1.0, 3.0, np.nan, 7.0, 9.0]), 3)
        np.testing.assert_array_equal(means[:1], [2.0])
        self.assertTrue(np.isnan(means[1]) and np.isnan(means[2]))

    def test_pressure_uses_density_and_speed(self):
        result = l1.with_pressure({"density_cm3": np.array([5.0]), "speed_km_s": np.array([400.0])})
        self.assertAlmostEqual(result["pressure_npa"][0], 1.6726e-6 * 5 * 400 ** 2)

    def test_pairs_are_split_at_the_test_period(self):
        reference = {"speed_km_s": np.arange(10, dtype=float)}
        other = {"speed_km_s": 2 * np.arange(10, dtype=float)}
        result = l1.compare_pair(reference, other, split_hour=4)["speed_km_s"]
        self.assertEqual((result["all"]["hours"], result["before_2026"]["hours"], result["2026"]["hours"]), (10, 4, 6))

    def test_cdf_fill_values_become_nan(self):
        class Cdf:
            def varget(self, name):
                return np.array([1.0, -1e31, 3.0])

            def varattsget(self, name):
                return {"FILLVAL": np.array([-1e31])}

        values = l1.cdf_values(Cdf(), "x")
        self.assertTrue(np.isnan(values[1]))
        self.assertEqual(values[2], 3.0)


class Solar1Test(unittest.TestCase):
    def test_swips_zeros_are_missing_and_unsorted_times_are_binned(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "oe_swips-l3_solar1_test.nc.gz"
            write_swips_l3(path, minutes=[1, 0, 0, 2], speed=[500.0, 400.0, 420.0, 0.0],
                           density=[5.0, 4.0, 6.0, 0.0], temperature=[1e5, 1e5, 1e5, 0.0])
            minutes = l1.read_solar1_swips([path], START, END)
        np.testing.assert_array_equal(minutes["speed_km_s"][:2], [410.0, 500.0])
        self.assertTrue(np.isnan(minutes["speed_km_s"][2]))
        self.assertTrue(np.isnan(minutes["pressure_npa"][2]))

    def test_l2_uses_uncorrected_moments_and_speed_from_the_vector(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "oe_swips-l2_solar1_test.nc.gz"
            raw = path.with_suffix("")
            with netCDF4.Dataset(raw, "w") as dataset:
                dataset.createDimension("sweep", 2)
                dataset.createDimension("coordinate", 3)
                time = dataset.createVariable("sweep_mid_time", "f8", ("sweep",))
                time.units = "microseconds since 1958-01-01T00:00:00, corrected for leap seconds"
                time[:] = [solar1_microseconds(START + timedelta(seconds=s)) for s in (10, 70)]
                dataset.createVariable("proton_v_uncorr_gsm", "f4", ("sweep", "coordinate"))[:] = [[-300.0, 0.0, 400.0], [0.0, 0.0, 0.0]]
                dataset.createVariable("proton_n_uncorr", "f4", ("sweep",))[:] = [4.0, -9999.0]
                dataset.createVariable("proton_t_uncorr", "f4", ("sweep",))[:] = [1e5, 1e5]
            path.write_bytes(gzip.compress(raw.read_bytes()))
            minutes = l1.read_solar1_swips_l2_uncorrected([path], START, END)
        self.assertAlmostEqual(minutes["speed_km_s"][0], 500.0)
        self.assertEqual(minutes["density_cm3"][0], 4.0)
        self.assertTrue(np.isnan(minutes["speed_km_s"][1]) and np.isnan(minutes["density_cm3"][1]))

    def test_mag_minute_with_a_bad_second_is_dropped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mag.nc"
            write_solar1_mag(path, bad_second=75)
            minutes = l1.read_solar1_mag([path], START, END)
        self.assertEqual(minutes["bz_gsm_nt"][0], -2.0)
        self.assertEqual(minutes["by_gsm_nt"][0], 2.0)
        self.assertAlmostEqual(minutes["bt_nt"][0], 3.0)
        self.assertTrue(np.isnan(minutes["bz_gsm_nt"][1]))
        self.assertEqual(minutes["bt_nt"][2], 0.0)

    def test_mag_units_are_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mag.nc"
            write_solar1_mag(path)
            with netCDF4.Dataset(path, "a") as dataset:
                dataset["b_gsm_min"].units = "gauss"
            with self.assertRaises(ValueError):
                l1.read_solar1_mag([path], START, END)


class OmniTest(unittest.TestCase):
    def test_one_minute_records_use_half_a_minute_as_centre(self):
        parsed = wind.parse_omni([omni_row(day=2, hour=0, minute=10, shift_s=600)], datetime(2024, 1, 1, tzinfo=UTC),
                                 cadence_minutes=1)
        self.assertEqual(parsed["measured_minute"][0], 1440 + 10 + 0.5 - 10)

    def test_omni_1min_file_lands_on_the_measurement_minute(self):
        row = omni_row(day=1, hour=1, minute=5, shift_s=1800, bz=-3.0, speed=450.0)
        row[0] = 2026
        start = datetime(2026, 1, 1, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "omni_min2026.asc"
            path.write_text(" ".join(str(v) for v in row) + "\n", encoding="ascii")
            minutes = l1.read_omni_1min([path], start, start + timedelta(hours=2))
        self.assertEqual(minutes["bz_gsm_nt"][35], -3.0)
        self.assertEqual(minutes["speed_km_s"][35], 450.0)
        self.assertEqual(int(np.isfinite(minutes["bz_gsm_nt"]).sum()), 1)


if __name__ == "__main__":
    unittest.main()
