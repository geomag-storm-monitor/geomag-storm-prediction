"""Run the Kp feature importance analysis fixed in kp_feature_importance_plan.json (#45).

Order of work, so that later steps cannot influence earlier ones:

1. Selection on cycles 23 and 24 only (1998 to 2019-11): univariate scores, redundancy clusters,
   forward selection from the quality columns, pruning by permutation importance.
2. Confirmation with the selected set fixed: selected set, the current-application reference and
   the full pool, three models, the forward fold (validates cycle 25) and three cycle folds.
3. Data-source ablation, full-pool permutation importance, L1 path and ranking stability.

Every model, fold, threshold rule and stopping rule comes from the plan file. The table must end
before 2026: January-October 2026 is the test period of #44 and is never read here.
"""

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from scipy.stats import spearmanr

TEST_START = pd.Timestamp("2026-01-01", tz="UTC")
TIME, LABEL = "forecast_time_utc", "label_g1_plus"
MODELS = ("logistic_regression", "gradient_boosting", "random_forest")


# ----------------------------------------------------------------------------- data and folds

def load_rows(plan, table_path):
    """Return the filtered table and a record of what the row filter removed."""
    table = pd.read_parquet(table_path).sort_values(TIME).reset_index(drop=True)
    if table[TIME].max() >= TEST_START:
        raise ValueError("The analysis table reaches 2026; the test period must not be read")
    rule = plan["row_filter"]
    keep = (table["bz_fraction"] >= rule["min_bz_fraction"]) & (table["plasma_fraction"] >= rule["min_plasma_fraction"])
    removed = {"rows": int((~keep).sum()), "events": int(table.loc[~keep, LABEL].sum()),
               "rows_kept": int(keep.sum()), "events_kept": int(table.loc[keep, LABEL].sum())}
    return table[keep].reset_index(drop=True), removed


def utc(text):
    return pd.Timestamp(text).tz_convert("UTC")


def cycles(plan):
    return {c["name"]: (utc(c["validation_start_utc"]), utc(c["validation_end_utc"])) for c in plan["folds"]["cycle_folds"]}


def in_ranges(times, ranges):
    mask = np.zeros(len(times), bool)
    for start, end in ranges:
        mask |= ((times >= start) & (times < end)).to_numpy()
    return mask


def fold(times, train_ranges, validation_range, gap_hours):
    """Boolean train and validation masks; training rows near a validation edge are dropped."""
    validation = in_ranges(times, [validation_range])
    train = in_ranges(times, train_ranges) & ~validation
    gap = pd.Timedelta(hours=gap_hours)
    for edge in validation_range:
        train &= ~((times > edge - gap) & (times < edge + gap)).to_numpy()
    return train, validation


def build_folds(plan, times):
    """Return {"selection": {...}, "confirmation": {...}, "aliases": {...}} with (train, validation) masks.

    A cycle fold identical to the forward fold (cycle 25: trained on cycles 23 and 24) is not fitted
    twice; it is listed in "aliases" and read from the forward fold.
    """
    spec, named = plan["folds"], cycles(plan)
    gap = spec["gap_hours"]
    selection = {item["name"]: fold(times, [named[item["train"]]], named[item["validation"]], gap)
                 for item in spec["selection_folds"]}
    confirmation = {}
    forward = spec["forward_fold"]
    confirmation[forward["name"]] = fold(
        times, [(times.min(), utc(forward["train_end_utc"]))],
        (utc(forward["validation_start_utc"]), utc(forward["validation_end_utc"])), gap)
    aliases = {}
    for name, validation_range in named.items():
        others = [r for other, r in named.items() if other != name]
        masks = fold(times, others, validation_range, gap)
        same = [key for key, existing in confirmation.items()
                if all(np.array_equal(a, b) for a, b in zip(existing, masks))]
        if same:
            aliases[name] = same[0]
        else:
            confirmation[name] = masks
    return {"selection": selection, "confirmation": confirmation, "aliases": aliases}


# ----------------------------------------------------------------------------- models and metrics

def make_model(plan, name, overrides=None):
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    params = dict(plan["models"][name])
    params.update(overrides or {})
    seed = plan["models"]["random_state"]
    impute = ("impute", SimpleImputer(strategy="median", keep_empty_features=True))
    if name == "logistic_regression":
        return Pipeline([impute, ("scale", StandardScaler()), ("model", LogisticRegression(random_state=seed, **params))])
    if name == "gradient_boosting":
        params.pop("implementation", None)
        return Pipeline([impute, ("model", HistGradientBoostingClassifier(random_state=seed, **params))])
    if name == "random_forest":
        params.pop("role", None)
        return Pipeline([impute, ("model", RandomForestClassifier(random_state=seed, n_jobs=-1, **params))])
    raise ValueError(f"Unknown model: {name}")


def average_precision(y, p):
    from sklearn.metrics import average_precision_score

    return float(average_precision_score(y, p))


def best_f1_threshold(y, p):
    from sklearn.metrics import precision_recall_curve

    precision, recall, thresholds = precision_recall_curve(y, p)
    with np.errstate(invalid="ignore", divide="ignore"):
        f1 = np.where(precision + recall > 0, 2 * precision * recall / (precision + recall), 0.0)[:-1]
    return float(thresholds[int(np.argmax(f1))]) if len(thresholds) else 0.5


def evaluate(plan, model_name, features, data, train, validation, with_threshold=True, overrides=None):
    """Fit on training rows and score validation rows; return metrics."""
    from sklearn.metrics import brier_score_loss, f1_score, precision_score, recall_score, roc_auc_score

    X, y = data[features], data[LABEL].to_numpy()
    model = make_model(plan, model_name, overrides).fit(X[train], y[train])
    p = model.predict_proba(X[validation])[:, 1]
    yv = y[validation]
    result = {"rows": int(validation.sum()), "events": int(yv.sum()), "average_precision": average_precision(yv, p),
              "roc_auc": float(roc_auc_score(yv, p)), "brier": float(brier_score_loss(yv, p))}
    if with_threshold:
        # Threshold from the chronologically last 20 % of training rows, using a model fitted on the rest.
        rows = np.flatnonzero(train)
        cut = rows[int(len(rows) * (1 - plan["metrics"]["threshold_tuning_fraction"]))]
        early, late = train & (np.arange(len(y)) < cut), train & (np.arange(len(y)) >= cut)
        tuner = make_model(plan, model_name, overrides).fit(X[early], y[early])
        threshold = best_f1_threshold(y[late], tuner.predict_proba(X[late])[:, 1])
        alert = p >= threshold
        result.update({"threshold": threshold, "precision": float(precision_score(yv, alert, zero_division=0)),
                       "recall": float(recall_score(yv, alert, zero_division=0)), "f1": float(f1_score(yv, alert, zero_division=0))})
    return result, model


def permutation_drop(model, X, y, groups, repeats, seed):
    """Mean and deviation of the average precision drop when each group's columns are shuffled together."""
    rng = np.random.default_rng(seed)
    base = average_precision(y, model.predict_proba(X)[:, 1])
    result = {}
    for name, columns in groups.items():
        drops = []
        for _ in range(repeats):
            shuffled = X.copy()
            order = rng.permutation(len(X))
            shuffled[columns] = X[columns].to_numpy()[order]
            drops.append(base - average_precision(y, model.predict_proba(shuffled)[:, 1]))
        result[name] = {"mean": float(np.mean(drops)), "std": float(np.std(drops))}
    return result


# ----------------------------------------------------------------------------- selection

def univariate(data, features, rows, sample_rows=20000):
    """Single-feature average precision (better sign) and mutual information on the given rows."""
    from sklearn.feature_selection import mutual_info_classif

    X = data.loc[rows, features]
    X = X.fillna(X.median())
    y = data.loc[rows, LABEL].to_numpy()
    scores = {}
    for name in features:
        up, down = average_precision(y, X[name]), average_precision(y, -X[name])
        scores[name] = {"average_precision": max(up, down), "sign": 1 if up >= down else -1}
    sample = np.random.default_rng(45).choice(len(X), size=min(sample_rows, len(X)), replace=False)
    information = mutual_info_classif(X.to_numpy()[sample], y[sample], random_state=45)
    for name, value in zip(features, information):
        scores[name]["mutual_information"] = float(value)
    return scores


def redundancy_clusters(data, features, rows, max_distance=0.1):
    """Complete-linkage clusters on 1 - |Spearman rho|; returns clusters and the correlation matrix."""
    rho = data.loc[rows, features].corr(method="spearman").fillna(0.0)
    distance = 1.0 - rho.abs().to_numpy()
    np.fill_diagonal(distance, 0.0)
    labels = fcluster(linkage(squareform(distance, checks=False), method="complete"), t=max_distance, criterion="distance")
    clusters = {}
    for name, label in zip(features, labels):
        clusters.setdefault(int(label), []).append(name)
    return list(clusters.values()), rho


def forward_selection(plan, data, base, candidates, folds, log=print):
    """Greedy forward selection by mean validation average precision over the selection folds."""
    rule = plan["selection"]["step_2_forward_selection"]
    overrides = {"max_iter": rule["max_iter"]}
    min_gain, max_features = rule["min_gain"], rule["max_features"]

    def score(features):
        return float(np.mean([evaluate(plan, "gradient_boosting", features, data, t, v, False, overrides)[0]["average_precision"]
                              for t, v in folds.values()]))

    selected, history = [], []
    current = score(base)
    history.append({"step": 0, "added": None, "score": current, "gain": None})
    remaining = list(candidates)
    while remaining and len(selected) < max_features:
        trials = {name: score(base + selected + [name]) for name in remaining}
        best = max(trials, key=trials.get)
        gain = trials[best] - current
        top = sorted(trials.items(), key=lambda item: -item[1])[:5]
        history.append({"step": len(selected) + 1, "added": best if gain >= min_gain else None, "score": trials[best],
                        "gain": gain, "top_candidates": [{"feature": f, "score": s} for f, s in top]})
        log(f"  step {len(selected) + 1}: best {best} score {trials[best]:.4f} gain {gain:+.4f}")
        if gain < min_gain:
            break
        selected.append(best)
        remaining.remove(best)
        current = trials[best]
    return selected, history, rule


def prune(plan, data, base, selected, folds):
    """Drop features whose permutation importance is <= 0 in every selection fold for both tree models."""
    repeats = plan["importance"]["permutation"]["n_repeats"]
    seed = plan["models"]["random_state"]
    features = base + selected
    weak = {name: 0 for name in selected}
    details = {}
    for fold_name, (train, validation) in folds.items():
        for model_name in ("gradient_boosting", "random_forest"):
            _, model = evaluate(plan, model_name, features, data, train, validation, False)
            drops = permutation_drop(model, data.loc[validation, features], data.loc[validation, LABEL].to_numpy(),
                                     {name: [name] for name in selected}, repeats, seed)
            details[f"{fold_name}/{model_name}"] = drops
            for name in selected:
                weak[name] += drops[name]["mean"] <= 0
    needed = 2 * len(folds)
    dropped = [name for name, count in weak.items() if count >= needed]
    return [name for name in selected if name not in dropped], dropped, details


# ----------------------------------------------------------------------------- confirmation

def compare_sets(plan, data, sets, folds, models=MODELS, with_threshold=True):
    return {set_name: {fold_name: {model: evaluate(plan, model, features, data, t, v, with_threshold)[0] for model in models}
                       for fold_name, (t, v) in folds.items()}
            for set_name, features in sets.items()}


def source_needed(plan, data, selected_features, groups, folds, selected_scores, aliases):
    """Apply the plan's rule for whether each data group used by the selected set is needed."""
    forward = plan["folds"]["forward_fold"]["name"]
    min_drop, min_cycles = plan["selection"]["source_min_drop"], plan["selection"]["source_min_cycle_folds"]
    result = {}
    for group, members in groups.items():
        if group == "quality" or not set(members) & set(selected_features):
            continue
        reduced = [f for f in selected_features if f not in members]
        reduced_scores = compare_sets(plan, data, {"reduced": reduced}, folds, ("gradient_boosting", "logistic_regression"), False)["reduced"]
        decision = {}
        for model in ("gradient_boosting", "logistic_regression"):
            drops = {fold_name: selected_scores[fold_name][model]["average_precision"] - reduced_scores[fold_name][model]["average_precision"]
                     for fold_name in folds}
            cycle_names = [c["name"] for c in plan["folds"]["cycle_folds"]]
            cycle_hits = sum(drops[aliases.get(name, name)] >= min_drop for name in cycle_names)
            decision[model] = {"drops": drops, "needed": bool(drops[forward] >= min_drop and cycle_hits >= min_cycles)}
        result[group] = {"removed_features": [f for f in members if f in selected_features],
                         "needed": any(d["needed"] for d in decision.values()), "by_model": decision}
    return result


def full_pool_permutation(plan, data, features, clusters, folds):
    repeats = plan["importance"]["permutation"]["n_repeats"]
    seed = plan["models"]["random_state"]
    groups = {name: [name] for name in features}
    groups.update({"cluster:" + "+".join(c): c for c in clusters if len(c) > 1})
    result = {}
    for fold_name, (train, validation) in folds.items():
        for model_name in plan["importance"]["permutation"]["models"]:
            _, model = evaluate(plan, model_name, features, data, train, validation, False)
            result[f"{fold_name}/{model_name}"] = permutation_drop(
                model, data.loc[validation, features], data.loc[validation, LABEL].to_numpy(), groups, repeats, seed)
    return result


def ranking_stability(permutation, features, fold_names):
    def vector(key):
        return [permutation[key][name]["mean"] for name in features]

    between_folds = {}
    for model in ("gradient_boosting", "logistic_regression", "random_forest"):
        keys = [f"{fold}/{model}" for fold in fold_names if f"{fold}/{model}" in permutation]
        pairs = {f"{a.split('/')[0]}~{b.split('/')[0]}": float(spearmanr(vector(a), vector(b)).statistic)
                 for i, a in enumerate(keys) for b in keys[i + 1:]}
        between_folds[model] = pairs
    between_models = {fold: float(spearmanr(vector(f"{fold}/gradient_boosting"), vector(f"{fold}/random_forest")).statistic)
                      for fold in fold_names if f"{fold}/random_forest" in permutation}
    return {"between_folds": between_folds, "gradient_boosting_vs_random_forest": between_models}


def l1_path(plan, data, features, folds):
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    result = {}
    for fold_name, (train, _) in folds.items():
        X, y = data.loc[train, features], data.loc[train, LABEL].to_numpy()
        entry = {}
        for c in sorted(plan["importance"]["l1_path"]["C"]):
            model = Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)), ("scale", StandardScaler()),
                              ("model", LogisticRegression(penalty="l1", solver="liblinear", C=c, class_weight="balanced", max_iter=2000))])
            coefficients = model.fit(X, y)[-1].coef_[0]
            for name, value in zip(features, coefficients):
                if value != 0 and name not in entry:
                    entry[name] = c
        result[fold_name] = sorted(entry.items(), key=lambda item: item[1])
    return result


# ----------------------------------------------------------------------------- driver

def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(plan_path, table_path=None, log=print):
    import sklearn

    started = time.time()
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    table_path = Path(table_path or plan["table"])
    data, removed = load_rows(plan, table_path)
    times = data[TIME]
    groups = plan["groups"]
    quality = list(groups["quality"])
    candidates = [f for name, members in groups.items() if name != "quality" for f in members]
    full_pool = quality + candidates
    folds = build_folds(plan, times)
    selection_rows = np.zeros(len(data), bool)
    for train, validation in folds["selection"].values():
        selection_rows |= train | validation

    log("1/3 selection on cycles 23 and 24")
    scores = univariate(data, candidates, selection_rows, plan["importance"]["mutual_information_sample_rows"])
    clusters, rho = redundancy_clusters(data, candidates, selection_rows, plan["importance"]["redundancy_max_distance"])
    representatives = [max(c, key=lambda f: scores[f]["average_precision"]) for c in clusters]
    representatives.sort(key=lambda f: -scores[f]["average_precision"])
    selected, history, _ = forward_selection(plan, data, quality, representatives, folds["selection"], log)
    kept, dropped, prune_details = prune(plan, data, quality, selected, folds["selection"])
    selected_features = quality + kept

    log("2/3 confirmation")
    sets = {"selected": selected_features, "app_v2_reference": plan["reference_sets"]["app_v2_reference"]["features"],
            "full_pool": full_pool}
    confirmation = compare_sets(plan, data, sets, folds["confirmation"])
    needed = source_needed(plan, data, selected_features, groups, folds["confirmation"], confirmation["selected"], folds["aliases"])

    log("3/3 sources, importance, L1 path, stability")
    ablation = {
        "alone": compare_sets(plan, data, {g: quality + m for g, m in groups.items() if g != "quality"},
                              folds["confirmation"], ("gradient_boosting", "logistic_regression"), False),
        "leave_one_out": compare_sets(plan, data, {g: [f for f in full_pool if f not in m] for g, m in groups.items() if g != "quality"},
                                      folds["confirmation"], ("gradient_boosting", "logistic_regression"), False),
    }
    permutation = full_pool_permutation(plan, data, full_pool, clusters, folds["confirmation"])
    l1_folds = {**folds["selection"], plan["folds"]["forward_fold"]["name"]: folds["confirmation"][plan["folds"]["forward_fold"]["name"]]}
    return {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "plan": {"path": str(plan_path), "sha256": sha256(plan_path), "version": plan["version"]},
        "table": {"path": str(table_path), "sha256": sha256(table_path)},
        "versions": {"scikit-learn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__},
        "row_filter": removed,
        "folds": {kind: {name: {"train_rows": int(t.sum()), "train_events": int(data.loc[t, LABEL].sum()),
                                "validation_rows": int(v.sum()), "validation_events": int(data.loc[v, LABEL].sum())}
                         for name, (t, v) in folds[kind].items()} for kind in ("selection", "confirmation")},
        "fold_aliases": folds["aliases"],
        "selection": {
            "univariate": scores,
            "clusters": [{"members": c, "representative": max(c, key=lambda f: scores[f]["average_precision"])} for c in clusters],
            "spearman": rho.round(4).to_dict(),
            "forward_history": history,
            "selected_before_pruning": selected,
            "pruned": dropped,
            "pruning_permutation": prune_details,
            "selected_features": selected_features,
        },
        "confirmation": confirmation,
        "source_needed": needed,
        "source_ablation": ablation,
        "full_pool_permutation": permutation,
        "ranking_stability": ranking_stability(permutation, full_pool, list(folds["confirmation"])),
        "l1_path": l1_path(plan, data, candidates, l1_folds),
        "runtime_s": round(time.time() - started, 1),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=Path("ml/evaluation/kp_feature_importance_plan.json"))
    parser.add_argument("--table", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-feature-importance/report.json"))
    args = parser.parse_args()
    report = run(args.plan, args.table)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Selected:", ", ".join(report["selection"]["selected_features"]))
    print(f"Report: {args.output} ({report['runtime_s']} s)")


if __name__ == "__main__":
    main()
