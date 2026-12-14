"""Tests of the one-time 2026 test: the frozen-model check, the run-once guard and episodes."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ml.evaluation import kp_test_2026 as test2026

PLAN = json.loads(Path("ml/evaluation/kp_test_plan_v3_2026.json").read_text(encoding="utf-8"))


def frame(labels, p, kp=None):
    times = pd.date_range("2026-03-01", periods=len(labels), freq="3h", tz="UTC")
    return pd.DataFrame({"forecast_time_utc": times, "epoch": (times.astype("int64") // 10**9),
                         "label_g1_plus": labels, "p": p,
                         "kp_thirds": kp if kp is not None else [15 if x else 5 for x in labels]})


class Test2026(unittest.TestCase):
    def test_a_changed_model_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pipeline" / "stages").mkdir(parents=True)
            (root / "pipeline" / "stages" / "part.txt").write_text("a")
            (root / "selection.json").write_text("{}")
            plan = {"model": {"path": str(root), "selection_sha256": test2026.sha256(root / "selection.json"),
                              "pipeline_sha256": test2026.pipeline_sha256(root / "pipeline")}}
            self.assertEqual(test2026.check_model(plan), {})
            (root / "pipeline" / "stages" / ".part.txt.crc").write_text("ignored")
            (root / "pipeline" / "_SUCCESS").write_text("")
            self.assertEqual(test2026.check_model(plan), {})
            (root / "pipeline" / "stages" / "part.txt").write_text("b")
            with self.assertRaises(ValueError):
                test2026.check_model(plan)

    def test_the_test_runs_once(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "report.json").write_text("{}")
            with self.assertRaises(FileExistsError):
                test2026.run(None, None, None, None, None, Path(directory))

    def test_episodes_and_onsets(self):
        data = frame([0, 1, 1, 0, 1, 0], [0.01, 0.05, 0.5, 0.2, np.nan, 0.0], kp=[5, 14, 17, 5, 15, 5])
        eligible = np.array([True, True, True, True, False, True])
        found = test2026.episodes(data, eligible, 0.11)
        self.assertEqual(len(found), 2)
        self.assertEqual((found[0]["blocks"], found[0]["max_kp_thirds"]), (2, 17))
        self.assertTrue(found[0]["alerted"])
        self.assertFalse(found[0]["onset_alerted"])
        self.assertEqual(found[1]["blocks_with_forecast"], 0)
        self.assertIsNone(found[1]["max_probability"])
        self.assertFalse(found[1]["alerted"])

    def test_l2_fills_only_minutes_without_l3_plasma(self):
        nan = np.nan
        l3 = {"bz_gsm_nt": np.ones(4), "speed_km_s": np.array([400.0, nan, nan, 500.0]),
              "density_cm3": np.array([5.0, nan, nan, nan])}
        l2 = {"speed_km_s": np.array([300.0, 310.0, nan, 320.0]), "density_cm3": np.array([4.0, 4.1, nan, 4.2])}
        values, count = test2026.with_l2_plasma(l3, l2)
        np.testing.assert_array_equal(values["speed_km_s"], [400.0, 310.0, nan, 500.0])
        np.testing.assert_array_equal(values["density_cm3"], [5.0, 4.1, nan, nan])  # minute 3 keeps L3
        self.assertEqual(count, 1)

    def test_period_metrics_use_only_their_blocks(self):
        data = frame([0, 1, 0, 0], [0.5, 0.5, 0.01, 0.01])
        bounds = (data["forecast_time_utc"][2].isoformat(), data["forecast_time_utc"][3].isoformat())
        acceptance = {"max_false_alert_blocks_per_30_days": 8, "min_episode_recall": 0.4,
                      "min_onset_recall": 0.25, "min_forecast_coverage": 0.6}
        found = test2026.period_metrics(data, np.ones(4, bool), 0.11, acceptance, bounds)
        self.assertEqual((found["blocks"], found["false_alert_blocks"], found["positive_blocks"]), (1, 0, 0))

    def test_the_plan_fixes_the_periods_inside_2026(self):
        for source in ("omni", "solar1"):
            start, end = test2026.period(PLAN, source)
            self.assertGreaterEqual(start.year, 2026)
            self.assertLessEqual(end.isoformat(), "2026-10-29T00:00:00+00:00")
            self.assertEqual(start.hour % 3, 0)


if __name__ == "__main__":
    unittest.main()
