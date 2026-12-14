"""Tests of the label-free SOLAR1 agreement check of kp-features-v4 on hand-made blocks."""

import unittest

import numpy as np
import pandas as pd

from ml.evaluation import kp_solar1_agreement_v4 as check

RULE = {"minimum_bz_minutes": 60, "minimum_plasma_minutes": 60,
        "minimum_newell_minutes": 60, "minimum_pressure_minutes": 60, "note": "text"}


def blocks(count, **values):
    frame = pd.DataFrame({"forecast_seconds": np.arange(count) * 10800,
                          "bz_minutes": 180, "plasma_minutes": 180,
                          "newell_minutes": 180, "pressure_minutes": 180})
    for name, value in values.items():
        frame[name] = value
    return frame


class AgreementTest(unittest.TestCase):
    def test_coverage_needs_every_minimum(self):
        frame = blocks(4)
        frame.loc[1, "newell_minutes"] = 59
        frame.loc[2, "pressure_minutes"] = np.nan  # a block without the count
        self.assertEqual(check.covered(frame, RULE).tolist(), [True, False, False, True])

    def test_a_spike_spoils_the_maximum_but_not_the_percentile(self):
        level = 400.0 + 10 * np.arange(20)
        omni = blocks(20, speed_max_km_s=level, speed_p95_km_s=level)
        spikes = level.copy()
        spikes[[3, 11]] = 1500.0
        solar1 = blocks(20, speed_max_km_s=spikes, speed_p95_km_s=level * 0.98)
        found = check.agreement(omni, solar1, ["speed_max_km_s", "speed_p95_km_s"])
        self.assertLess(found["speed_max_km_s"]["correlation"], 0.5)
        self.assertAlmostEqual(found["speed_p95_km_s"]["correlation"], 1.0)
        self.assertAlmostEqual(found["speed_p95_km_s"]["median_solar1_to_omni_ratio"], 0.98)
        self.assertEqual(found["speed_max_km_s"]["share_solar1_above_omni_by_20_percent"], 0.1)
        self.assertEqual(found["speed_p95_km_s"]["share_solar1_above_omni_by_20_percent"], 0.0)
        self.assertEqual(found["speed_p95_km_s"]["blocks"], 20)


if __name__ == "__main__":
    unittest.main()
