"""Label-free check of kp-features-v4: SOLAR1 vs OMNI agreement of the maxima and the 0.95 percentiles.

Section solar1_agreement of ml/training/kp_model_plan_v4.json. For the forecast times of
June-October 2026 the script computes kp-features-v3 (maxima) and kp-features-v4 (0.95
percentile) from OMNI 1-min (the training source) and from SOLAR1 science files (the app's
live source) with the shared feature code, keeps the blocks where both sources meet the joint
coverage rule and compares the sources per feature.

No Kp file is opened: the check reads only the OMNI cache and the SOLAR1 files. Its result is
reported and does not choose the percentile, the model or the threshold. Spark does not touch
files here, but the ML container is used as for the other Spark jobs.
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from ml.evaluation import kp_test_2026 as test_2026
from ml.training import build_kp_table_v3 as table_v3
from ml.training.omni_sources import epoch_minute, load_minutes
from packages.contracts.src.kp import (
    BLOCK, COUPLING_MINUTE_VALUES, FEATURES_V3, FEATURES_V4, PEAKS_V4, PERCENTILE_V4,
)

PLAN = Path("ml/training/kp_model_plan_v4.json")
# Periods of SOLAR1 plasma (SWiPS L3, then L2 uncorrected), from the v3 test plan.
TEST_PLAN_V3 = Path("ml/evaluation/kp_test_plan_v3_2026.json")


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def omni_minutes(cache_dir, start, end):
    """OMNI minutes on [start - 3 h, end) as {COUPLING_MINUTE_VALUES: array} and the first minute."""
    provenance = json.loads((cache_dir / "provenance.json").read_text(encoding="utf-8"))
    if provenance.get("shift_method") != table_v3.SHIFT_METHOD:
        raise ValueError(f"{cache_dir} must use the {table_v3.SHIFT_METHOD} shift")
    first = start - BLOCK
    return load_minutes(cache_dir, first, end, COUPLING_MINUTE_VALUES), first


def block_features(spark, first, minutes, start, end):
    """v3 and v4 features of the blocks with forecast times in [start, end), one pandas row per block."""
    v3, _ = table_v3.minute_features(spark, epoch_minute(first), minutes)
    v4, _ = table_v3.minute_features(spark, epoch_minute(first), minutes, PERCENTILE_V4)
    frame = v3.merge(v4[["forecast_seconds", *PEAKS_V4.values()]], on="forecast_seconds")
    inside = (frame["forecast_seconds"] >= start.timestamp()) & (frame["forecast_seconds"] < end.timestamp())
    return frame[inside].reset_index(drop=True)


def covered(frame, rule):
    keep = np.ones(len(frame), bool)
    for key, minimum in rule.items():
        if key.startswith("minimum_"):
            keep &= (frame[key.removeprefix("minimum_")].fillna(0) >= minimum).to_numpy()
    return keep


def agreement(omni, solar1, names):
    """feature_agreement plus the share of blocks where SOLAR1 exceeds OMNI by more than 20%."""
    result = test_2026.feature_agreement(omni, solar1, names)
    for name in names:
        a, b = omni[name].to_numpy(float), solar1[name].to_numpy(float)
        ok = np.isfinite(a) & np.isfinite(b) & (a > 0)
        result[name]["share_solar1_above_omni_by_20_percent"] = (
            float(np.mean(b[ok] > 1.2 * a[ok])) if ok.any() else None)
    return result


def compare(joined, both):
    omni = joined.loc[both].rename(columns=lambda c: c.removesuffix("_omni"))
    solar1 = joined.loc[both].rename(columns=lambda c: c.removesuffix("_solar1"))
    names = [*FEATURES_V3, *[PEAKS_V4[name] for name in FEATURES_V3 if name in PEAKS_V4]]
    names = [name for name in names if name not in ("doy_cos", "ut_cos")]  # the same in both sources
    return {"blocks": int(both.sum()), "features": agreement(omni, solar1, names)}


def run(spark, plan_path, omni_cache, raw, output):
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    check = plan["solar1_agreement"]
    start, end = (utc(text) for text in check["forecast_times_utc"])
    rule = plan["coverage_rule"]

    minutes, first = omni_minutes(omni_cache, start, end)
    omni = block_features(spark, first, minutes, start, end)
    minutes, first, files = test_2026.solar1_minutes(raw, start, end)
    solar1 = block_features(spark, first, minutes, start, end)

    joined = omni.assign(ok=covered(omni, rule)).merge(
        solar1.assign(ok=covered(solar1, rule)), on="forecast_seconds", suffixes=("_omni", "_solar1"))
    both = (joined["ok_omni"] & joined["ok_solar1"]).to_numpy()
    report = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "plan": {"path": str(plan_path), "sha256": sha256(plan_path),
                 "fixed_before_results_utc": plan["fixed_before_results_utc"]},
        "labels": "none: no Kp file was opened",
        "forecast_times_utc": check["forecast_times_utc"],
        "percentile": PERCENTILE_V4,
        "peaks": PEAKS_V4,
        "coverage_rule": rule,
        "inputs": {"omni_cache": str(omni_cache), "solar1": files},
        "blocks": {"omni": len(omni), "solar1": len(solar1), "joined": len(joined),
                   "omni_covered": int(joined["ok_omni"].sum()), "solar1_covered": int(joined["ok_solar1"].sum())},
        "all": compare(joined, both),
        "periods": {},
    }
    periods = json.loads(TEST_PLAN_V3.read_text(encoding="utf-8"))["sources"]["solar1"]["periods_utc"]
    seconds = joined["forecast_seconds"].to_numpy()
    for name, (a, b) in periods.items():
        inside = (seconds >= utc(a).timestamp()) & (seconds < utc(b).timestamp())
        report["periods"][name] = {"forecast_times_utc": [a, b], **compare(joined, both & inside)}
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def table(report):
    """Plain-text table: correlation and median ratio of each maximum next to its percentile."""
    lines = []
    for title, part in [("all", report["all"]), *report["periods"].items()]:
        lines.append(f"{title}: {part['blocks']} blocks")
        for peak, p95 in PEAKS_V4.items():
            a, b = part["features"][peak], part["features"][p95]
            lines.append(f"  {peak:18} r={a['correlation']:.3f} ratio={a['median_solar1_to_omni_ratio']:.3f} "
                         f">+20%={a['share_solar1_above_omni_by_20_percent']:.3f} | "
                         f"{p95:18} r={b['correlation']:.3f} ratio={b['median_solar1_to_omni_ratio']:.3f} "
                         f">+20%={b['share_solar1_above_omni_by_20_percent']:.3f}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--omni-cache", type=Path, default=Path("data/processed/omni-1min-test"))
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-solar1-agreement-v4"))
    args = parser.parse_args()
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.appName("kp-features-v4 SOLAR1 agreement").master("local[4]")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .config("spark.ui.enabled", "false")
             .getOrCreate())
    report = run(spark, args.plan, args.omni_cache, args.raw_dir, args.output)
    print(table(report))
    print(f"Report: {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
