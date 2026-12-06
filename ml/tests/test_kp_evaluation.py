import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from ml.evaluation.prepare_kp_splits import EXCLUDED, assign_blocks, audit
from ml.training.fetch_kp_history import discover_year
from packages.contracts.src.kp import BLOCK


class ChronologicalSplitTest(unittest.TestCase):
    def test_gap_and_quarantine_remove_whole_positive_episodes(self):
        start = datetime(2024, 1, 1, tzinfo=UTC)
        times = [start + index * BLOCK for index in range(12)]
        labels = [0, 1, 1, 1, 1, 0, 1, 1, 0, None, 1, 0]
        exclusions = [
            (times[3], times[4], "boundary"),
            (times[7], times[8], "pilot"),
        ]
        split, reasons, episodes = assign_blocks(times, labels, (times[3], times[9]), exclusions)
        self.assertEqual(split, [
            "train", EXCLUDED, EXCLUDED, EXCLUDED, EXCLUDED, "validation",
            EXCLUDED, EXCLUDED, "validation", "test", "test", "test",
        ])
        self.assertEqual(reasons[1], ["adjacent_positive_episode"])
        self.assertEqual(reasons[3], ["boundary"])
        self.assertEqual(reasons[7], ["pilot"])
        self.assertEqual(episodes, [1, 6, 10])

    def test_audit_denominators_include_missing_rows_but_not_unlabeled_class(self):
        start = datetime(2024, 1, 1, tzinfo=UTC)
        rows = [
            {"epoch": int((start + index * BLOCK).timestamp()), "label_g1_plus": label,
             "bz_minutes": count, "speed_minutes": count, "density_minutes": count}
            for index, (label, count) in enumerate(((1, 180), (0, 90), (None, 0)))
        ]
        annual, splits = audit(rows, ["train"] * 3, {0})
        self.assertEqual(annual["2024"]["g1_plus_share"], 0.5)
        self.assertEqual(splits["train"]["bz_minutes_coverage"], 0.5)
        self.assertEqual(splits["train"]["g1_plus_episode_starts"], 1)
        self.assertAlmostEqual(splits["train"]["all_features_present_share"], 2 / 3)


class ArchiveSelectionTest(unittest.TestCase):
    def test_discovery_chooses_latest_processing_version_for_each_day(self):
        start = datetime(2020, 1, 1, tzinfo=UTC).date()
        names = [
            "oe_m1m_dscovr_s20200101000000_e20200101235959_p20200102001000_pub.nc.gz",
            "oe_m1m_dscovr_s20200101000000_e20200101235959_p20200202001000_pub.nc.gz",
            "oe_m1m_dscovr_s20191231000000_e20191231235959_p20200101001000_pub.nc.gz",
        ]
        with patch("ml.training.fetch_kp_history.list_objects", return_value=[(n, 123) for n in names]):
            selected = discover_year("m1m", 2020, start, start + timedelta(days=1))
        self.assertEqual(len(selected), 1)
        self.assertTrue(selected[0]["url"].endswith(names[1]))
        self.assertEqual(selected[0]["bytes"], 123)
