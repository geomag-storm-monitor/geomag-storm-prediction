import json
import tempfile
import unittest
from pathlib import Path

from ml.evaluation import kp_feature_count_curve as curve
from ml.evaluation import kp_feature_importance as fi
from ml.tests.test_kp_feature_importance import small_plan, synthetic_table


class CurveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        root = Path(cls.directory.name)
        cls.table_path, cls.plan_path, cls.report_path = root / "t.parquet", root / "plan.json", root / "report.json"
        synthetic_table().to_parquet(cls.table_path)
        plan = small_plan()
        plan["table"] = str(cls.table_path)
        cls.plan_path.write_text(json.dumps(plan), encoding="utf-8")
        report = fi.run(cls.plan_path, cls.table_path, log=lambda *_: None)
        cls.report_path.write_text(json.dumps(report), encoding="utf-8")
        cls.report = report

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_curve_continues_past_the_plan_and_reproduces_its_selection(self):
        result = curve.run(self.plan_path, self.report_path, max_features=10, log=lambda *_: None)

        planned = self.report["selection"]["selected_before_pruning"]
        added = [step["added"] for step in result["steps"]]
        self.assertTrue(result["exploratory"])
        self.assertEqual(added[:len(planned)], planned)
        self.assertEqual(len(added), len(self.report["selection"]["clusters"]))
        self.assertEqual([point["features"] for point in result["curve"]], list(range(len(added) + 1)))
        self.assertIsNone(result["curve"][0]["last_added"])
        first = result["curve"][1]["scores"]
        self.assertEqual(set(first), set(fi.build_folds(small_plan(), synthetic_table()[fi.TIME])["confirmation"]))
        self.assertEqual(set(first["forward_cycle_25"]), {"gradient_boosting", "logistic_regression"})

    def test_report_from_another_plan_is_refused(self):
        other = Path(self.directory.name) / "other_plan.json"
        plan = json.loads(self.plan_path.read_text(encoding="utf-8"))
        plan["selection"]["step_2_forward_selection"]["min_gain"] = 0.5
        other.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaises(ValueError):
            curve.run(other, self.report_path, max_features=3, log=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
