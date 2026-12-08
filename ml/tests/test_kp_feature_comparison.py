import unittest

import numpy as np
from pyspark.sql import SparkSession

from ml.evaluation import compare_kp_features as comparison


class BootstrapTest(unittest.TestCase):
    def test_weeks_are_resampled_whole(self):
        times = np.array([0, 3600, 7 * 86400, 7 * 86400 + 3600])
        for sample in comparison.week_samples(times, 20, np.random.default_rng(0)):
            self.assertIn(sample.tolist(), ([0, 1, 0, 1], [0, 1, 2, 3], [2, 3, 0, 1], [2, 3, 2, 3]))

    def test_every_subset_is_a_candidate(self):
        names = {candidate["features"] for candidate in comparison.candidates()}
        self.assertEqual(names, set(comparison.SUBSETS))

    def test_interval_excludes_draw_if_either_fold_has_no_positives(self):
        times = np.array([0, 7 * 86400])
        labels = np.array([0, 1])
        good = (times, labels, np.array([0.1, 0.9]))
        bad = (times, labels, np.array([0.9, 0.1]))
        full = np.array([0, 1])
        negative_only = np.array([0, 0])
        samples = [[full, negative_only, full], [full, full, negative_only]]

        bounds, draws_used = comparison.interval([good, good], [bad, good], samples)

        self.assertEqual(draws_used, 1)
        self.assertEqual(bounds, [0.25, 0.25])

    def test_interval_is_unavailable_without_valid_draws(self):
        prediction = (np.array([0, 7 * 86400]), np.array([0, 1]), np.array([0.1, 0.9]))
        samples = [[np.array([0, 0])]]

        self.assertEqual(comparison.interval([prediction], [prediction], samples), (None, 0))


class CouplingFeatureTest(unittest.TestCase):
    def test_missing_bz_stays_missing(self):
        spark = (SparkSession.builder.master("local[1]").appName("v-Bs test")
                 .config("spark.ui.enabled", "false").getOrCreate())
        try:
            frame = spark.createDataFrame(
                [(1, -5.0, -9.0, 400.0), (2, 3.0, -1.0, 500.0), (3, None, None, 450.0)],
                "id INT, bz_gsm_mean_nt DOUBLE, bz_min_nt DOUBLE, speed_mean_km_s DOUBLE",
            )
            rows = comparison.with_vbs(frame).orderBy("id").collect()
        finally:
            spark.stop()
        self.assertEqual([(row.vbs_mean, row.vbs_min) for row in rows],
                         [(2000.0, 3600.0), (0.0, 500.0), (None, None)])


if __name__ == "__main__":
    unittest.main()
