import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from ml.evaluation import kp_feature_pool as pool
from ml.training.omni_sources import epoch_minute, year_bounds


def blocks(**fields):
    """One-block (1, 180) arrays; missing fields are NaN."""
    base = {name: np.full((1, 180), np.nan) for name in pool.MINUTE_FIELDS}
    for name, value in fields.items():
        base[name] = np.broadcast_to(np.asarray(value, float), (1, 180)).copy()
    return base


class HelperTest(unittest.TestCase):
    def test_fraction_ignores_missing_minutes(self):
        x = np.array([[-1.0, 2.0, np.nan, -3.0]])
        np.testing.assert_allclose(pool.fraction(x < 0, np.isfinite(x)), [2 / 3])
        self.assertTrue(np.isnan(pool.fraction(np.zeros((1, 2), bool), np.zeros((1, 2), bool))[0]))

    def test_longest_run_is_a_share_of_the_window(self):
        mask = np.array([[True, True, False, True, True, True, False, False, True, False]])
        np.testing.assert_allclose(pool.longest_run(mask), [0.3])

    def test_trend_and_step(self):
        x = np.concatenate([np.full(60, 400.0), np.full(60, 450.0), np.full(60, 600.0)])[None, :]
        np.testing.assert_allclose(pool.trend(x), [200.0])
        np.testing.assert_allclose(pool.largest_step(x), [150.0])

    def test_coupling_for_purely_southward_field(self):
        c = pool.coupling(blocks(bz_gsm_nt=-10.0, by_gsm_nt=0.0, bt_nt=10.0, speed_km_s=500.0,
                                 density_cm3=5.0))
        self.assertAlmostEqual(c["ey"][0, 0], 5.0)
        self.assertAlmostEqual(c["sin2_half"][0, 0], 1.0)
        self.assertAlmostEqual(c["newell"][0, 0], 500 ** (4 / 3) * 10 ** (2 / 3))
        self.assertAlmostEqual(c["epsilon"][0, 0], 0.01989 * 500 * 100)
        self.assertAlmostEqual(c["boyle"][0, 0], 25.0 + 117.0)
        self.assertAlmostEqual(c["pressure"][0, 0], 1.6726e-6 * 5 * 500 ** 2)

    def test_northward_field_has_no_coupling(self):
        c = pool.coupling(blocks(bz_gsm_nt=10.0, by_gsm_nt=0.0, bt_nt=10.0, speed_km_s=500.0))
        self.assertEqual(c["ey"][0, 0], 0.0)
        self.assertAlmostEqual(c["newell"][0, 0], 0.0)


class WindowFeatureTest(unittest.TestCase):
    def test_values_and_missing_data(self):
        bz = np.full(180, -5.0)
        bz[:90] = np.nan
        current = blocks(bz_gsm_nt=bz, by_gsm_nt=0.0, bx_gse_nt=0.0, bt_nt=5.0, speed_km_s=400.0,
                         imf_spacecraft=51.0, x_gse_re=240.0)
        features = pool.window_features(current, blocks())
        self.assertAlmostEqual(features["bz_fraction"][0], 0.5)
        self.assertAlmostEqual(features["bz_south_fraction"][0], 1.0)
        self.assertAlmostEqual(features["bz_south_longest_run"][0], 0.5)
        self.assertAlmostEqual(features["ey_mean_mv_m"][0], 2.0)
        self.assertAlmostEqual(features["imf_wind_share"][0], 1.0)
        self.assertAlmostEqual(features["l1_delay_min"][0], 240 * 6371 / 400 / 60)
        self.assertTrue(np.isnan(features["density_mean_cm3"][0]))
        self.assertTrue(np.isnan(features["prev_bz_mean_nt"][0]))


class IndexFeatureTest(unittest.TestCase):
    def test_only_values_known_before_t_are_used(self):
        t = datetime(2024, 1, 2, 6, tzinfo=UTC)
        start_hour = epoch_minute(datetime(2024, 1, 1, tzinfo=UTC)) // 60
        dst = np.arange(48, dtype=float) * -1  # value = -(hours since 1 Jan 00:00)
        f107 = np.full(48, np.nan)
        f107[12], f107[36] = 150.0, 999.0  # 1 Jan noon and 2 Jan noon
        kp = {t - timedelta(hours=3): 20, t - timedelta(hours=6): 10, t: 30}
        result = pool.index_features([t], kp, start_hour, dst, f107)
        # t is hour 30; the last Dst hour used is 28 ([28, 29) ended at t - 1 h).
        self.assertEqual(result["dst_last_nt"][0], -28.0)
        self.assertEqual(result["dst_min_6h_nt"][0], -28.0)
        self.assertEqual(result["dst_change_3h_nt"][0], -3.0)
        self.assertEqual(result["f107_prev_day_sfu"][0], 150.0)
        self.assertEqual(result["kp_prev_thirds"][0], 20)
        self.assertEqual(result["kp_prev2_thirds"][0], 10)
        self.assertEqual(result["kp_max_24h_thirds"][0], 20)


def write_cache(directory, year, bz):
    start, end = year_bounds(year)
    fields = {name: np.full(end - start, np.nan, np.float32) for name in pool.MINUTE_FIELDS}
    fields["bz_gsm_nt"][:] = bz
    np.savez_compressed(directory / f"omni_1min_{year}.npz", start_minute=np.int64(start), **fields)


def write_kp(directory, year, code):
    lines = ["# test"]
    day = datetime(year, 1, 1)
    while day.year == year:
        lines.append(f"{day:%y%m%d}" + "0" * 6 + f"{code:02d}" * 8)
        day += timedelta(days=1)
    (directory / f"Kp_def{year}.wdc").write_text("\n".join(lines), encoding="ascii")


def write_omni2(directory, year):
    hours = (datetime(year + 1, 1, 1) - datetime(year, 1, 1)).days * 24
    rows = []
    for h in range(hours):
        row = ["0"] * 55
        row[0], row[1], row[2] = str(year), str(h // 24 + 1), str(h % 24)
        row[pool.OMNI2_DST], row[pool.OMNI2_F107] = "-20", "100.0"
        rows.append(" ".join(row))
    (directory / f"omni2_{year}.dat").write_text("\n".join(rows), encoding="ascii")


class BuildTableTest(unittest.TestCase):
    def test_table_aligns_windows_labels_and_years(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("cache", "kp", "omni2"):
                (root / name).mkdir()
            write_cache(root / "cache", 2024, -1.0)
            write_cache(root / "cache", 2025, -2.0)
            (root / "cache" / "provenance.json").write_text(json.dumps({"files": {}}), encoding="utf-8")
            write_kp(root / "kp", 2024, 30)
            write_kp(root / "kp", 2025, 50)
            write_omni2(root / "omni2", 2024)
            write_omni2(root / "omni2", 2025)
            table, provenance = pool.build_table(root / "cache", root / "kp", root / "omni2", 2024, 2025)

            # 2024 starts at 03:00 (no earlier year); 2025 ends at 21:00 (label of 2026 excluded).
            self.assertEqual(table["forecast_time_utc"].iloc[0].to_pydatetime(), datetime(2024, 1, 1, 3, tzinfo=UTC))
            self.assertEqual(table["forecast_time_utc"].iloc[-1].to_pydatetime(), datetime(2025, 12, 31, 21, tzinfo=UTC))
            self.assertEqual(len(table), 366 * 8 + 365 * 8 - 1)
            first_2025 = table[table["forecast_time_utc"] == datetime(2025, 1, 1, 0, tzinfo=UTC)].iloc[0]
            # Input [31 Dec 21:00, 1 Jan 00:00) is 2024 data; the label block is 2025 (Kp 5o).
            self.assertEqual(first_2025["bz_mean_nt"], -1.0)
            self.assertEqual(first_2025["kp_prev_thirds"], 9)
            self.assertEqual(first_2025["label_kp_thirds"], 15)
            self.assertEqual(first_2025["label_g1_plus"], 1)
            second_2025 = table[table["forecast_time_utc"] == datetime(2025, 1, 1, 3, tzinfo=UTC)].iloc[0]
            self.assertEqual(second_2025["bz_mean_nt"], -2.0)
            self.assertEqual(second_2025["prev_bz_mean_nt"], -1.0)
            self.assertEqual(provenance["rows"], len(table))
            self.assertEqual(provenance["g1_plus_rows"], 365 * 8)


if __name__ == "__main__":
    unittest.main()
