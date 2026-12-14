"""Exploratory curve of model quality against the number of selected features (#45).

Not part of the fixed plan: it continues the plan's forward selection past its stopping rule to
see where quality levels off. Selection still uses only the selection folds (cycles 23 and 24);
every prefix of the selected list is then scored on the confirmation folds, including the forward
fold that validates cycle 25. The first steps reproduce the report's selection, which is checked.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from ml.evaluation import kp_feature_importance as fi


def selection_score(plan, data, features, folds):
    overrides = {"max_iter": plan["selection"]["step_2_forward_selection"]["max_iter"]}
    return float(np.mean([fi.evaluate(plan, "gradient_boosting", features, data, t, v, False, overrides)[0]["average_precision"]
                          for t, v in folds.values()]))


def run(plan_path, report_path, max_features, log=print):
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    if report["plan"]["sha256"] != fi.sha256(plan_path):
        raise ValueError("The report was produced with a different plan file")
    data, _ = fi.load_rows(plan, plan["table"])
    folds = fi.build_folds(plan, data[fi.TIME])
    quality = list(plan["groups"]["quality"])
    remaining = [c["representative"] for c in report["selection"]["clusters"]]

    selected, steps = [], []
    current = selection_score(plan, data, quality, folds["selection"])
    while remaining and len(selected) < max_features:
        trials = {name: selection_score(plan, data, quality + selected + [name], folds["selection"]) for name in remaining}
        best = max(trials, key=trials.get)
        steps.append({"step": len(selected) + 1, "added": best, "selection_score": trials[best], "gain": trials[best] - current})
        log(f"  step {len(selected) + 1}: {best} {trials[best]:.4f} ({trials[best] - current:+.4f})")
        selected.append(best)
        remaining.remove(best)
        current = trials[best]

    planned = report["selection"]["selected_before_pruning"]
    if selected[:len(planned)] != planned:
        raise ValueError(f"Continued selection does not reproduce the report: {selected[:len(planned)]} vs {planned}")

    log("scoring prefixes on the confirmation folds")
    curve = []
    for count in range(len(selected) + 1):
        features = quality + selected[:count]
        scores = {fold: {model: fi.evaluate(plan, model, features, data, t, v, False)[0]["average_precision"]
                         for model in ("gradient_boosting", "logistic_regression")}
                  for fold, (t, v) in folds["confirmation"].items()}
        curve.append({"features": count, "last_added": selected[count - 1] if count else None, "scores": scores})
        log(f"  {count:2d} features: cycle 25 boosting {scores['forward_cycle_25']['gradient_boosting']:.3f}")
    return {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "exploratory": True,
        "note": "Forward selection continued past the plan's stopping rule; the plan's selected set is the first "
                f"{len(planned)} steps. Scores are average precision without thresholds.",
        "plan": report["plan"],
        "planned_selection": planned,
        "steps": steps,
        "curve": curve,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=Path("ml/evaluation/kp_feature_importance_plan_no_indices.json"))
    parser.add_argument("--report", type=Path, default=Path("data/processed/kp-feature-importance-no-indices/report.json"))
    parser.add_argument("--max-features", type=int, default=15)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.plan, args.report, args.max_features)
    output = args.output or args.report.parent / "feature_count_curve.json"
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Curve: {output}")


if __name__ == "__main__":
    main()
