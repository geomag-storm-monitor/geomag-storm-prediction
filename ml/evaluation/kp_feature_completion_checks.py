"""Checks added after the #45 runs: Bz+speed-only sets and a rerun of the no-indices selection.

The issue asks for a Bz+speed-only variant, which the fixed plan scored only as separate groups,
and for the report to be reproducible from the plan file. Writes completion_checks.json next to the
no-indices report.
"""
import json
import numpy as np
from ml.evaluation import kp_feature_importance as fi



def main():
    out = {}
    plan = json.load(open("ml/evaluation/kp_feature_importance_plan_no_indices.json", encoding="utf-8"))
    report = json.load(open("data/processed/kp-feature-importance-no-indices/report.json"))
    assert report["plan"]["sha256"] == fi.sha256("ml/evaluation/kp_feature_importance_plan_no_indices.json")
    data, _ = fi.load_rows(plan, plan["table"])
    folds = fi.build_folds(plan, data[fi.TIME])
    g = plan["groups"]
    quality = list(g["quality"])
    sets = {"bz_speed_only": quality + g["bz"] + g["speed"], "bz_speed_coupling_only": quality + g["bz"] + g["speed"] + g["bz_speed_coupling"]}
    res = fi.compare_sets(plan, data, sets, folds["confirmation"])
    for s, f in res.items():
        for fold, m in f.items():
            print(s, fold, {k: round(v["average_precision"], 3) for k, v in m.items()}, "F1 gb", round(m["gradient_boosting"]["f1"], 3))
    out["ablation"] = {s: {fold: {k: v["average_precision"] for k, v in m.items()} for fold, m in f.items()} for s, f in res.items()}

    candidates = [f for n, m in g.items() if n != "quality" for f in m]
    rows = np.zeros(len(data), bool)
    for t, v in folds["selection"].values():
        rows |= t | v
    scores = fi.univariate(data, candidates, rows, plan["importance"]["mutual_information_sample_rows"])
    clusters, _ = fi.redundancy_clusters(data, candidates, rows, plan["importance"]["redundancy_max_distance"])
    reps = sorted([max(c, key=lambda f: scores[f]["average_precision"]) for c in clusters], key=lambda f: -scores[f]["average_precision"])
    selected, history, _ = fi.forward_selection(plan, data, quality, reps, folds["selection"], log=print)
    old = report["selection"]["forward_history"]
    same_clusters = sorted(map(sorted, clusters)) == sorted(sorted(c["members"]) for c in report["selection"]["clusters"])
    max_diff = max(abs(a["score"] - b["score"]) for a, b in zip(history, old))
    print("clusters identical:", same_clusters, "| selected identical:", selected == report["selection"]["selected_before_pruning"],
          "| steps:", len(history), len(old), "| max score diff:", max_diff)
    out["reproducibility"] = {"clusters_identical": same_clusters, "selected": selected, "selected_identical": selected == report["selection"]["selected_before_pruning"], "max_score_difference": max_diff}
    json.dump(out, open("data/processed/kp-feature-importance-no-indices/completion_checks.json", "w"), indent=2)


if __name__ == "__main__":
    main()
