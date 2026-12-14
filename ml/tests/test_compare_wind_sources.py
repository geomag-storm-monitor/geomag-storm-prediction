import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from ml.evaluation import compare_wind_sources as sources

START = datetime(2024, 1, 1, tzinfo=UTC)


def omni_row(day=1, hour=0, minute=0, shift_s=3600, bz=-5.0, speed=400.0, imf_sc=51):
    row = [9999.99] * sources.OMNI_COLUMNS
    row[:4] = [2024, day, hour, minute]
    row[sources.OMNI_IMF_SPACECRAFT] = imf_sc
    row[sources.OMNI_PLASMA_SPACECRAFT] = 99
    row[sources.OMNI_TIMESHIFT] = shift_s
    row[sources.OMNI_SYMH] = -20
    for name, (*_, column, fill) in sources.FIELDS.items():
        row[column] = fill
    row[sources.FIELDS["bz_gsm_nt"][3]] = bz
    row[sources.FIELDS["speed_km_s"][3]] = speed
    return row


class OmniTest(unittest.TestCase):
    def test_time_shift_is_removed_from_the_record_centre(self):
        parsed = sources.parse_omni([omni_row(day=2, hour=1, minute=5, shift_s=1800)], START)
        # Tag 1 Jan + 1 day + 65 min, centre +2.5 min, minus 30 min of shift.
        self.assertEqual(parsed["measured_minute"][0], 1440 + 65 + 2.5 - 30)
        self.assertEqual(parsed["tag_minute"][0], 1440 + 65)

    def test_fill_values_and_missing_shift_become_nan(self):
        parsed = sources.parse_omni([omni_row(), omni_row(shift_s=sources.OMNI_TIMESHIFT_FILL)], START)
        self.assertTrue(np.isnan(parsed["values"]["density_cm3"][0]))
        self.assertEqual(parsed["values"]["bz_gsm_nt"][0], -5.0)
        self.assertTrue(np.isnan(parsed["measured_minute"][1]))
        self.assertTrue(np.isnan(parsed["values"]["bz_gsm_nt"][1]))

    def test_plasma_spacecraft_is_used_when_imf_is_missing(self):
        row = omni_row(imf_sc=99)
        row[sources.OMNI_PLASMA_SPACECRAFT] = 71
        self.assertEqual(sources.parse_omni([row], START)["spacecraft"][0], 71)


class HourlyMeanTest(unittest.TestCase):
    def test_minute_hours_need_the_minimum_count(self):
        minutes = np.full(120, np.nan)
        minutes[:30] = 2.0
        minutes[60:89] = 4.0
        means = sources.hourly_means_from_minutes(minutes, 30)
        self.assertEqual(means[0], 2.0)
        self.assertTrue(np.isnan(means[1]))

    def test_samples_are_binned_by_hour_and_outside_samples_ignored(self):
        minute = np.array([-1.0, 0.0, 59.9, 60.0, 600.0, np.nan])
        values = np.array([100.0, 1.0, 3.0, 5.0, 7.0, 9.0])
        means = sources.hourly_means_from_samples(minute, values, 2, 1)
        np.testing.assert_array_equal(means, [2.0, 5.0])

    def test_hourly_mode_picks_the_most_frequent_spacecraft(self):
        minute = np.array([1.0, 2.0, 3.0, 70.0])
        codes = np.array([71, 51, 51, 99])
        np.testing.assert_array_equal(sources.hourly_mode(minute, codes, 2), [51, 0])


class DisagreementTest(unittest.TestCase):
    def test_speed_rule_needs_absolute_and_relative_difference(self):
        reference = np.array([400.0, 400.0, 900.0, np.nan])
        other = np.array([520.0, 480.0, 1010.0, 500.0])
        np.testing.assert_array_equal(sources.speed_disagrees(reference, other), [True, False, False, False])

    def test_density_rule_is_symmetric(self):
        reference = np.array([2.0, 2.0, 2.0])
        other = np.array([4.1, 0.9, 3.0])
        np.testing.assert_array_equal(sources.density_disagrees(reference, other), [True, True, False])

    def test_episodes_merge_short_gaps_and_drop_short_runs(self):
        bad = np.zeros(20, dtype=bool)
        bad[[1, 2, 5, 6]] = True    # gap of 2 h merges into one episode of 4 bad hours
        bad[[10, 11]] = True        # too short
        bad[[15, 16, 17]] = True    # exactly the minimum
        self.assertEqual(sources.episodes(bad), [(1, 6), (15, 17)])

    def test_statistics_report_ratio_only_when_requested(self):
        reference = np.array([1.0, 2.0, 3.0, np.nan])
        other = np.array([2.0, 4.0, 6.0, 1.0])
        stats = sources.pair_statistics(reference, other, ratio=True)
        self.assertEqual(stats["hours"], 3)
        self.assertAlmostEqual(stats["correlation"], 1.0)
        self.assertEqual(stats["median_ratio"], 2.0)
        self.assertNotIn("median_ratio", sources.pair_statistics(reference, other, ratio=False))


class ReviewRegressionTest(unittest.TestCase):
    def test_zero_paired_hours_give_no_percentage(self):
        self.assertIsNone(sources.bad_percent(0, 0))
        self.assertEqual(sources.bad_percent(0, 10), 0.0)
        self.assertEqual(sources.bad_percent(1, 3), 33.3)

    def test_summary_shows_missing_percentage_as_not_available(self):
        report = {"comparison": {}, "ace_checks": [],
                  "disagreement": {"speed_km_s": {"per_year": {2024: {"bad_percent": None}, 2025: {"bad_percent": 1.5}}}}}
        self.assertIn("2024:n/a 2025:1.5%", sources.summary(report))

    def test_report_json_has_null_instead_of_nan_and_infinity(self):
        report = {"a": float("nan"), "b": [np.float64(np.inf), -np.inf, 1.5], "c": {"d": np.int64(3), "e": None}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "out" / "report.json"
            sources.write_report(path, report)
            text = path.read_text(encoding="utf-8")
        self.assertNotIn("NaN", text)
        self.assertNotIn("Infinity", text)
        self.assertEqual(json.loads(text), {"a": None, "b": [None, None, 1.5], "c": {"d": 3, "e": None}})

    def test_constant_pairs_give_null_correlation_in_json(self):
        stats = sources.pair_statistics(np.array([1.0, 1.0, 1.0]), np.array([2.0, 3.0, 4.0]), ratio=False)
        self.assertIsNone(sources.json_safe(stats)["correlation"])

    def test_both_wind_codes_are_counted_together(self):
        self.assertEqual(sources.spacecraft_hours(np.array([51, 52, 52, 71, 0])), {"ACE": 1, "Wind": 3, "none": 1})

    def test_split_wind_codes_win_the_hourly_mode(self):
        # 4 Wind minutes reported as 51 and 52 against 3 ACE minutes in one hour.
        minute = np.arange(7, dtype=float)
        codes = np.array([51, 51, 52, 52, 71, 71, 71])
        np.testing.assert_array_equal(sources.merge_wind_codes(codes), [51, 51, 51, 51, 71, 71, 71])
        self.assertEqual(sources.hourly_mode(minute, codes, 1)[0], 71)
        self.assertEqual(sources.hourly_mode(minute, sources.merge_wind_codes(codes), 1)[0], 51)


class AceTest(unittest.TestCase):
    def test_only_status_zero_minutes_enter_hourly_means(self):
        lines = [":Data_list: 20240102_ace_swepam_1m.txt", "# header"]
        for minute in range(40):
            status, speed = (0, 500.0) if minute < 30 else (9, -9999.9)
            lines.append(f"2024 01 02  00{minute:02d}   60311   0   {status}   5.0   {speed}   1.00e+05")
        lines.append("2024 01 02  0059   60311   0   0   -9999.9   -9999.9   -1.00e+05")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "20240102_ace_swepam_1m.txt"
            path.write_text("\n".join(lines), encoding="ascii")
            hourly = sources.read_ace_hourly([path], START, 48)
        self.assertEqual(hourly["speed_km_s"][24], 500.0)
        self.assertEqual(hourly["density_cm3"][24], 5.0)
        self.assertTrue(np.isnan(hourly["speed_km_s"][25]))

    def test_consecutive_files_form_one_period(self):
        names = ["20240511_ace_swepam_1m.txt", "20240510_ace_swepam_1m.txt", "20240513_ace_swepam_1m.txt"]
        runs = sources.ace_periods(names)
        self.assertEqual([[day.day for day in run] for run in runs], [[10, 11], [13]])


if __name__ == "__main__":
    unittest.main()
