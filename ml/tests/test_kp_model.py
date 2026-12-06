import unittest

import numpy as np

from ml.evaluation.kp_metrics import alert_metrics, average_precision, episode_starts
from ml.training.train_kp_model import choose_alert_policy


class KpMetricsTest(unittest.TestCase):
    def test_constant_probability_has_average_precision_equal_to_prevalence(self):
        labels = np.array([0, 1, 0, 1, 0])
        self.assertAlmostEqual(average_precision(labels, np.repeat(0.1, 5)), 0.4)
        self.assertAlmostEqual(average_precision(labels, np.array([0.0, 0.9, 0.1, 0.8, 0.2])), 1.0)

    def test_missing_forecast_counts_against_onset_and_unconditional_recall(self):
        times = np.array([0, 3, 6, 12, 15]) * 3600
        labels = np.array([0, 1, 1, 1, 0])
        eligible = np.array([True, False, True, True, True])
        alerts = np.array([False, False, True, False, True])
        result = alert_metrics(times, labels, alerts, eligible, period_days=30)
        self.assertEqual(episode_starts(times, labels).tolist(), [False, True, False, True, False])
        self.assertEqual(result["positive_blocks_without_forecast"], 1)
        self.assertEqual(result["recall"], 1 / 3)
        self.assertEqual(result["recall_given_forecast"], 1 / 2)
        self.assertEqual(result["episode_recall"], 1 / 2)
        self.assertEqual(result["onset_recall"], 0)
        self.assertEqual(result["false_alert_blocks_per_30_days"], 1)

    def test_policy_requires_recent_bz_and_respects_false_alert_budget(self):
        arrays = (np.arange(5) * 10800, np.array([0, 1, 0, 1, 0]),
                  np.array([150, 150, 150, 150, 150]), np.array([60, 60, 60, 0, 60]),
                  np.array([0.1, 0.9, 0.6, 0.95, 0.05]))
        plan = {"minimum_bz_minutes_options": [1], "minimum_recent_bz_minutes": 1,
                "acceptance": {"max_false_alert_blocks_per_30_days": 0, "min_episode_recall": 0.5,
                               "min_onset_recall": 0.5, "min_forecast_coverage": 0.6}}
        policy = choose_alert_policy(arrays, plan, days=30)
        self.assertTrue(policy["meets_acceptance"])
        self.assertGreater(policy["probability_threshold"], 0.6)
        self.assertEqual(policy["true_alert_blocks"], 1)
        self.assertEqual(policy["positive_blocks_without_forecast"], 1)
