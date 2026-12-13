import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ml.evaluation import kp_feature_importance as fi

PLAN = Path("ml/evaluation/kp_feature_importance_plan.json")


def synthetic_table(seed=1, step="3D"):
    """Rows 1998-2025 where label depends on 'signal'; 'twin' duplicates it and 'noise' is unrelated."""
    rng = np.random.default_rng(seed)
    times = pd.date_range("1998-01-01 03:00", "2025-12-31 21:00", freq=step, tz="UTC")
    signal = rng.normal(size=len(times))
    table = pd.DataFrame({
        fi.TIME: times,
        "bz_fraction": 1.0,
        "plasma_fraction": 1.0,
        "signal": signal,
        "twin": 2 * signal + rng.normal(scale=0.01, size=len(times)),
        "noise": rng.normal(size=len(times)),
        "weak": signal + rng.normal(scale=3.0, size=len(times)),
    })
    table[fi.LABEL] = (signal + rng.normal(scale=0.5, size=len(times)) > 1.6).astype(int)
    return table


def small_plan():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    plan["models"]["gradient_boosting"].update({"max_iter": 20})
    plan["models"]["random_forest"].update({"n_estimators": 20, "max_depth": 4})
    plan["selection"]["step_2_forward_selection"].update({"max_iter": 20})
    plan["importance"]["permutation"]["n_repeats"] = 2
    plan["importance"]["mutual_information_sample_rows"] = 1000
    plan["groups"] = {"quality": ["bz_fraction", "plasma_fraction"], "main": ["signal", "twin", "weak"], "other": ["noise"]}
    plan["reference_sets"]["app_v2_reference"]["features"] = ["bz_fraction", "plasma_fraction", "weak"]
    return plan


class FoldTest(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(PLAN.read_text(encoding="utf-8"))
        self.times = synthetic_table(step="3h")[fi.TIME]
        self.folds = fi.build_folds(self.plan, self.times)

    def test_selection_never_touches_cycle_25(self):
        cycle_25 = (self.times >= pd.Timestamp("2019-12-01", tz="UTC")).to_numpy()
        for train, validation in self.folds["selection"].values():
            self.assertFalse((train | validation)[cycle_25].any())
            self.assertFalse((train & validation).any())

    def test_training_rows_keep_the_gap_from_validation_edges(self):
        train, validation = self.folds["confirmation"]["forward_cycle_25"]
        edge = pd.Timestamp("2019-12-01", tz="UTC")
        self.assertGreaterEqual((edge - self.times[train].max()).total_seconds(), 24 * 3600)
        self.assertEqual(self.times[validation].min(), edge)
        train, _ = self.folds["confirmation"]["cycle_24"]
        near = (self.times > pd.Timestamp("2008-11-30", tz="UTC")) & (self.times < pd.Timestamp("2008-12-02", tz="UTC"))
        self.assertFalse(train[near.to_numpy()].any())

    def test_cycle_25_fold_is_read_from_the_forward_fold(self):
        self.assertEqual(self.folds["aliases"], {"cycle_25": "forward_cycle_25"})
        self.assertNotIn("cycle_25", self.folds["confirmation"])
        self.assertEqual(set(self.folds["confirmation"]), {"forward_cycle_25", "cycle_23", "cycle_24"})

    def test_cycle_fold_trains_on_the_other_two_cycles(self):
        train, validation = self.folds["confirmation"]["cycle_24"]
        years = self.times.dt.year
        self.assertTrue(train[(years == 2003).to_numpy()].all())
        self.assertTrue(train[(years == 2022).to_numpy()].all())
        self.assertTrue(validation[(years == 2014).to_numpy()].all())


class HelperTest(unittest.TestCase):
    def test_threshold_maximizes_f1(self):
        y = np.array([0, 0, 0, 1, 1])
        p = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
        self.assertEqual(fi.best_f1_threshold(y, p), 0.8)

    def test_complete_linkage_does_not_chain(self):
        rng = np.random.default_rng(3)
        z = rng.normal(size=5000)
        data = pd.DataFrame({"a": z + rng.normal(scale=0.4, size=5000), "b": z,
                             "c": z + rng.normal(scale=0.4, size=5000), "d": rng.normal(size=5000)})
        clusters, rho = fi.redundancy_clusters(data, list(data), np.ones(5000, bool))
        self.assertLess(abs(rho.loc["a", "c"]), 0.9)
        self.assertGreater(abs(rho.loc["a", "b"]), 0.9)
        self.assertFalse(any({"a", "c"} <= set(c) for c in clusters))
        self.assertIn(["d"], clusters)

    def test_negative_duplicates_share_a_cluster(self):
        x = np.random.default_rng(4).normal(size=1000)
        data = pd.DataFrame({"x": x, "minus_x": -x})
        clusters, _ = fi.redundancy_clusters(data, list(data), np.ones(1000, bool))
        self.assertEqual(len(clusters), 1)

    def test_permutation_hurts_the_informative_feature_most(self):
        plan = small_plan()
        data = synthetic_table()
        rows = np.ones(len(data), bool)
        _, model = fi.evaluate(plan, "gradient_boosting", ["signal", "noise"], data, rows, rows, False)
        drops = fi.permutation_drop(model, data[["signal", "noise"]], data[fi.LABEL].to_numpy(),
                                    {"signal": ["signal"], "noise": ["noise"]}, 2, 0)
        self.assertGreater(drops["signal"]["mean"], drops["noise"]["mean"] + 0.1)


class LoadRowsTest(unittest.TestCase):
    def test_filter_and_test_period_guard(self):
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            table = synthetic_table()
            table.loc[0, "plasma_fraction"] = 0.1
            path = Path(directory) / "t.parquet"
            table.to_parquet(path)
            rows, removed = fi.load_rows(plan, path)
            self.assertEqual(removed["rows"], 1)
            self.assertEqual(len(rows), len(table) - 1)
            late = pd.concat([table, table.tail(1).assign(**{fi.TIME: pd.Timestamp("2026-01-01", tz="UTC")})])
            late.to_parquet(path)
            with self.assertRaises(ValueError):
                fi.load_rows(plan, path)


class RunTest(unittest.TestCase):
    def test_end_to_end_selects_one_of_the_twins_and_not_noise(self):
        with tempfile.TemporaryDirectory() as directory:
            table_path, plan_path = Path(directory) / "t.parquet", Path(directory) / "plan.json"
            synthetic_table().to_parquet(table_path)
            plan_path.write_text(json.dumps(small_plan()), encoding="utf-8")
            report = fi.run(plan_path, table_path, log=lambda *_: None)

        selected = report["selection"]["selected_features"]
        self.assertEqual(selected[:2], ["bz_fraction", "plasma_fraction"])
        self.assertEqual(len({"signal", "twin"} & set(selected)), 1)
        self.assertNotIn("noise", selected)
        self.assertTrue(any({"signal", "twin"} <= set(c["members"]) for c in report["selection"]["clusters"]))
        self.assertEqual(set(report["confirmation"]), {"selected", "app_v2_reference", "full_pool"})
        forward = report["confirmation"]["selected"]["forward_cycle_25"]
        self.assertEqual(set(forward), set(fi.MODELS))
        self.assertGreater(forward["gradient_boosting"]["average_precision"],
                           report["confirmation"]["app_v2_reference"]["forward_cycle_25"]["gradient_boosting"]["average_precision"])
        self.assertIn("main", report["source_needed"])
        self.assertTrue(report["source_needed"]["main"]["needed"])
        self.assertIn("main", report["source_ablation"]["leave_one_out"])
        self.assertIn("forward_cycle_25/random_forest", report["full_pool_permutation"])
        self.assertIn("forward_cycle_25", report["l1_path"])


if __name__ == "__main__":
    unittest.main()
