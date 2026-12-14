"""Checks asked for in the review of #45: the OMNI shift method and the coverage of joint inputs.

1. Shift method. The cache moves OMNI records from bow-shock time back to L1 time with a
   61-minute running median of the shift. The centred median also uses the 30 later records,
   so the minute a value lands in can depend on data after it. This script compares the
   centred, trailing (no later record) and per-record shifts: minute coverage, minutes that
   differ from the centred cache, rows kept by the row filter and the confirmation scores of
   the chosen 8-feature set (plan kp_feature_importance_plan_no_indices.json, its folds,
   models and threshold rule).
2. Joint coverage. The row filter counts minutes with Bz and with speed separately, while
   Newell needs Bz, By and speed in the same minute, Ey Bz and speed, and pressure density and
   speed. This script counts those joint minutes per block, the rows and events a joint rule
   would remove, and the confirmation scores under that rule.

These are follow-up checks after the fixed analysis, not part of its plan. Only 1998-2025 is
read; the caches must not contain 2026.
"""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ml.evaluation import kp_feature_importance as fi
from ml.evaluation import kp_feature_pool as pool
from ml.training.omni_sources import load_minutes

FIRST_YEAR, LAST_YEAR = 1998, 2025
CHOSEN = ["newell_mean", "newell_last60_mean", "pressure_max_npa", "doy_cos",
          "speed_max_km_s", "ey_max_mv_m", "ut_cos", "ey_mean_mv_m"]
MODELS = ("gradient_boosting", "logistic_regression")
MINIMUM_MINUTES = 60
JOINT = {
    "newell": ("bz_gsm_nt", "by_gsm_nt", "speed_km_s"),
    "ey": ("bz_gsm_nt", "speed_km_s"),
    "pressure": ("density_cm3", "speed_km_s"),
}


def check_cache(cache_dir):
    provenance = json.loads((cache_dir / "provenance.json").read_text(encoding="utf-8"))
    if provenance.get("includes_test_period") or (cache_dir / "omni_1min_2026.npz").exists():
        raise ValueError(f"{cache_dir} contains the 2026 test period")
    return provenance


def block_minutes(cache_dir):
    """Per 3-hour block of 1998-2025 (forecast times as in the pool table): valid minutes of
    Bz, speed, the joint inputs of each coupling value, and a hash of where Bz landed."""
    names = ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3")
    rows = []
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        start, end = datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
        data = load_minutes(cache_dir, start, end, names)
        ok = {name: np.isfinite(data[name]).reshape(-1, pool.BLOCK_MINUTES) for name in names}
        frame = pd.DataFrame({
            "forecast_time_utc": pd.date_range(start, end, freq="3h", inclusive="right"),
            "bz_minutes": ok["bz_gsm_nt"].sum(axis=1),
            "speed_minutes": ok["speed_km_s"].sum(axis=1),
            **{f"{name}_minutes": np.logical_and.reduce([ok[f] for f in fields]).sum(axis=1)
               for name, fields in JOINT.items()},
        })
        rows.append(frame)
    return pd.concat(rows, ignore_index=True)


def minute_differences(reference_dir, other_dir):
    """Minutes of 1998-2025 where Bz or speed differs between two caches (value or presence)."""
    total = {"minutes": 0, "bz_differs": 0, "speed_differs": 0, "bz_presence_differs": 0}
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        start, end = datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
        a = load_minutes(reference_dir, start, end, ["bz_gsm_nt", "speed_km_s"])
        b = load_minutes(other_dir, start, end, ["bz_gsm_nt", "speed_km_s"])
        total["minutes"] += len(a["bz_gsm_nt"])
        for name, key in (("bz_gsm_nt", "bz_differs"), ("speed_km_s", "speed_differs")):
            x, y = a[name], b[name]
            same = (np.isnan(x) & np.isnan(y)) | (x == y)
            total[key] += int((~same).sum())
        total["bz_presence_differs"] += int((np.isfinite(a["bz_gsm_nt"]) != np.isfinite(b["bz_gsm_nt"])).sum())
    return total


def pool_table(cache_dir, kp_dir, omni2_dir, path):
    """The #45 pool table built from one cache; cached as Parquet at path."""
    if path.exists():
        return pd.read_parquet(path)
    table, _ = pool.build_table(cache_dir, kp_dir, omni2_dir, FIRST_YEAR, LAST_YEAR)
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(path, index=False)
    return table


def filtered(plan, table, keep):
    """Rows kept by a rule and what it removed, sorted by time as fi.load_rows does."""
    table = table.sort_values(fi.TIME).reset_index(drop=True)
    keep = keep(table)
    removed = {"rows_kept": int(keep.sum()), "events_kept": int(table.loc[keep, fi.LABEL].sum()),
               "rows_removed": int((~keep).sum()), "events_removed": int(table.loc[~keep, fi.LABEL].sum())}
    return table[keep].reset_index(drop=True), removed


def scores(plan, data):
    features = plan["groups"]["quality"] + CHOSEN
    folds = fi.build_folds(plan, data[fi.TIME])["confirmation"]
    result = fi.compare_sets(plan, data, {"chosen": features}, folds, models=MODELS)["chosen"]
    return {fold: {model: {key: round(value, 4) for key, value in metrics.items()
                           if key in ("average_precision", "f1", "precision", "recall", "events", "rows")}
                   for model, metrics in by_model.items()}
            for fold, by_model in result.items()}


def plan_rule(plan):
    rule = plan["row_filter"]
    return lambda t: ((t["bz_fraction"] >= rule["min_bz_fraction"])
                      & (t["plasma_fraction"] >= rule["min_plasma_fraction"])).to_numpy()


def run(plan_path, caches, kp_dir, omni2_dir, output_dir, log=print):
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    report = {"created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
              "plan": {"path": str(plan_path), "sha256": fi.sha256(plan_path)},
              "period": f"forecast times of {FIRST_YEAR} to {LAST_YEAR}", "shift": {}, "joint_coverage": {}}
    for method, cache_dir in caches.items():
        started = time.monotonic()
        provenance = check_cache(cache_dir)
        if provenance.get("shift_method", "centered") != method:
            raise ValueError(f"{cache_dir} was built with another shift method")
        years = provenance["years"].values()
        table = pool_table(cache_dir, kp_dir, omni2_dir, output_dir / f"pool-{method}.parquet")
        data, removed = filtered(plan, table, plan_rule(plan))
        report["shift"][method] = {
            "cache": str(cache_dir), "time_basis": provenance["time_basis"],
            "bz_minute_coverage_percent": round(float(np.mean([y["coverage_percent"]["bz_gsm_nt"] for y in years])), 2),
            "speed_minute_coverage_percent": round(float(np.mean([y["coverage_percent"]["speed_km_s"] for y in years])), 2),
            "minutes_with_merged_bz_records": int(sum(y["merged_minutes"].get("bz_gsm_nt", 0) for y in years)),
            "differences_from_centered": minute_differences(caches["centered"], cache_dir),
            "row_filter": removed,
            "confirmation": scores(plan, data),
        }
        log(method, json.dumps(report["shift"][method]["confirmation"]), f"{time.monotonic() - started:.0f} s")

    # Joint coverage on the cache the model uses (centred), with the same pool table.
    minutes = block_minutes(caches["centered"])
    table = pool_table(caches["centered"], kp_dir, omni2_dir, output_dir / "pool-centered.parquet")
    table = table.merge(minutes, on="forecast_time_utc", how="left", validate="one_to_one")
    current = plan_rule(plan)
    joint = lambda t: (current(t) & (t["newell_minutes"] >= MINIMUM_MINUTES).to_numpy()
                       & (t["pressure_minutes"] >= MINIMUM_MINUTES).to_numpy())
    passing = current(table)
    report["joint_coverage"] = {
        "blocks_passing_the_current_rule": int(passing.sum()),
        **{f"of_them_below_{MINIMUM_MINUTES}_{name}_minutes": int((passing & (table[f"{name}_minutes"] < MINIMUM_MINUTES)).sum())
           for name in JOINT},
        **{f"of_them_without_{name}_minutes": int((passing & (table[f"{name}_minutes"] == 0)).sum()) for name in JOINT},
        "minutes_with_bz_but_no_by": None,
        "rules": {},
    }
    for name, rule in (("current_bz_and_speed", current), ("joint_newell_and_pressure", joint)):
        data, removed = filtered(plan, table, rule)
        report["joint_coverage"]["rules"][name] = {"row_filter": removed, "confirmation": scores(plan, data)}
        log(name, removed)
    mismatch = 0
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        start, end = datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
        d = load_minutes(caches["centered"], start, end, ["bz_gsm_nt", "by_gsm_nt"])
        mismatch += int((np.isfinite(d["bz_gsm_nt"]) & ~np.isfinite(d["by_gsm_nt"])).sum())
    report["joint_coverage"]["minutes_with_bz_but_no_by"] = mismatch

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=Path("ml/evaluation/kp_feature_importance_plan_no_indices.json"))
    parser.add_argument("--centered", type=Path, default=Path("data/processed/omni-1min-centered"))
    parser.add_argument("--trailing", type=Path, default=Path("data/processed/omni-1min-trailing"))
    parser.add_argument("--record", type=Path, default=Path("data/processed/omni-1min-record"))
    parser.add_argument("--kp-dir", type=Path, default=Path("data/raw/kp-gfz"))
    parser.add_argument("--omni2-dir", type=Path, default=Path("data/raw/omni2"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-review-checks"))
    args = parser.parse_args()
    caches = {"centered": args.centered, "trailing": args.trailing, "record": args.record}
    run(args.plan, caches, args.kp_dir, args.omni2_dir, args.output)
    print(f"Report: {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
