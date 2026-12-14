"""Run the one-time test of kp-g1-v3 on January-October 2026 (ml/evaluation/kp_test_plan_v3_2026.json).

The model, its threshold and its coverage rule are frozen: the script checks the model's
checksums against the plan and never fits anything. It scores two sources with the same
feature code as training:

- OMNI 1-min 2026 (the training source), from a cache built with --test-period;
- SOLAR1 MAG L3 and SWiPS L3 science files (the app's live source), from 9 June; where SWiPS
  L3 is empty (from 19 July) SWiPS L2 uncorrected values. SOLAR1 results are also given for
  the L3 and the L2 period separately.

The report is written once: the script refuses to run when it already exists. Runs in the ML
container, because loading the Spark model reads Parquet.
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from ml.evaluation import compare_l1_sources as l1
from ml.evaluation.kp_metrics import alert_metrics, episode_starts, meets_acceptance, probability_metrics
from ml.training import build_kp_table_v3 as table_v3
from ml.training import train_kp_model_v3 as v3
from ml.training.omni_sources import epoch_minute
from packages.contracts.src.kp import COUPLING_MINUTE_VALUES, FEATURES_V3

LABEL = v3.LABEL
SOLAR1_SOURCE = ("NOAA SWFO SOLAR1 MAG L3 science b_gsm_min and SWiPS L3 protons (L2 uncorrected where L3 "
                 "is empty), L1 measurement time")
PLASMA = ("speed_km_s", "density_cm3")


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pipeline_sha256(root):
    """sha256 over the sorted relative paths and sha256 of every file except .crc and _SUCCESS."""
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".crc")
                       and p.name != "_SUCCESS"):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def check_model(plan):
    """The model's selection.json; refuses a model that differs from the one fixed in the plan."""
    root = Path(plan["model"]["path"])
    if sha256(root / "selection.json") != plan["model"]["selection_sha256"]:
        raise ValueError("selection.json differs from the model fixed in the test plan")
    if pipeline_sha256(root / "pipeline") != plan["model"]["pipeline_sha256"]:
        raise ValueError("The pipeline differs from the model fixed in the test plan")
    return json.loads((root / "selection.json").read_text(encoding="utf-8"))


def period(plan, source):
    start, end = (utc(text) for text in plan["sources"][source]["forecast_times_utc"])
    return start, end


def omni_features(spark, cache_dir, start, end):
    provenance = json.loads((cache_dir / "provenance.json").read_text(encoding="utf-8"))
    if provenance.get("shift_method") != table_v3.SHIFT_METHOD:
        raise ValueError(f"{cache_dir} must use the {table_v3.SHIFT_METHOD} shift")
    features, minutes = table_v3.measurement_features(spark, cache_dir, start.year - 1, end.year)
    return features, {"cache": str(cache_dir), "time_basis": provenance["time_basis"], "minutes": minutes,
                      "files": {k: v for k, v in provenance["files"].items() if k.endswith(f"{end.year}.asc")}}


def solar1_minutes(raw, start, end):
    """SOLAR1 minutes on [start - 3 h, end) as {COUPLING_MINUTE_VALUES: array}, and the files read."""
    first = start - table_v3.BLOCK
    mag = sorted((raw / "solar1" / "mag-l3_science").glob("sci_mag-l3_solar1_*_pub.nc"))
    swips = sorted((raw / "solar1" / "swips-l3").glob("oe_swips-l3_solar1_*.nc.gz"))
    swips_l2 = sorted((raw / "solar1" / "swips-l2").glob("oe_swips-l2_solar1_*.nc.gz"))
    if not mag or not swips or not swips_l2:
        raise FileNotFoundError(f"No SOLAR1 MAG, SWiPS L3 or SWiPS L2 files in {raw / 'solar1'}")
    values = {**l1.read_solar1_mag(mag, first, end), **l1.read_solar1_swips(swips, first, end)}
    l2 = l1.read_solar1_swips_l2_uncorrected(swips_l2, first, end)
    values, from_l2 = with_l2_plasma(values, l2)
    files = {name: {"files": len(paths), "first": paths[0].name, "last": paths[-1].name}
             for name, paths in (("mag", mag), ("swips_l3", swips), ("swips_l2", swips_l2))}
    files["plasma_minutes"] = {"l3": int(np.isfinite(values["speed_km_s"]).sum() - from_l2), "l2_uncorrected": from_l2}
    return {name: values[name] for name in COUPLING_MINUTE_VALUES}, first, files


def with_l2_plasma(values, l2):
    """Speed and density from L2 in minutes where L3 has neither; returns the values and that count."""
    use = ~np.isfinite(values["speed_km_s"]) & ~np.isfinite(values["density_cm3"])
    use &= np.isfinite(l2["speed_km_s"]) | np.isfinite(l2["density_cm3"])
    result = dict(values)
    for name in PLASMA:
        result[name] = np.where(use, l2[name], values[name])
    return result, int(use.sum())


def solar1_features(spark, raw, start, end):
    minutes, first, files = solar1_minutes(raw, start, end)
    frame, rows = table_v3.minute_features(spark, epoch_minute(first), minutes)
    return table_v3.spark_features(spark, frame), {"minutes": rows, **files}


def scored_table(spark, model, plan_v3, features, labels, start, end, source):
    """Rows of [start, end) with features, labels and the model's probability p."""
    import pandas as pd

    frame = table_v3.to_pandas(table_v3.assemble(spark, features, labels, start, end))
    frame["wind_source"] = source
    missing = int(frame[LABEL].isna().sum())
    frame = frame[frame[LABEL].notna()].copy()
    frame[LABEL] = frame[LABEL].astype(int)
    frame["epoch"] = (frame["forecast_time_utc"] - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)
    frame = frame.reset_index(drop=True)
    frame["p"] = v3.predict(spark, model, frame, plan_v3)
    return frame, missing


def metrics(frame, eligible, threshold, days, acceptance):
    labels = frame[LABEL].to_numpy()
    p = frame["p"].to_numpy()
    alerts = alert_metrics(frame["epoch"].to_numpy(), labels, eligible & (p >= threshold), eligible, days)
    return {
        "no_skill_average_precision": float(labels[eligible].mean()) if eligible.any() else None,
        **probability_metrics(labels[eligible], p[eligible]),
        **alerts,
        "meets_acceptance": bool(meets_acceptance(alerts, acceptance)),
    }


def period_metrics(frame, eligible, threshold, acceptance, bounds):
    """metrics() on the rows with forecast times in [bounds[0], bounds[1])."""
    start, end = (utc(text) for text in bounds)
    rows = ((frame["forecast_time_utc"] >= start) & (frame["forecast_time_utc"] < end)).to_numpy()
    part = frame[rows].reset_index(drop=True)
    return {"forecast_times_utc": list(bounds),
            **metrics(part, eligible[rows], threshold, (end - start) / timedelta(days=1), acceptance)}


def episodes(frame, eligible, threshold):
    """Every G1+ episode: consecutive G1+ blocks, as in the alert metrics."""
    labels, times = frame[LABEL].to_numpy(), frame["epoch"].to_numpy()
    starts = episode_starts(times, labels)
    groups = np.cumsum(starts)
    p = np.where(eligible, frame["p"].to_numpy(), np.nan)
    found = []
    for group in np.unique(groups[labels == 1]):
        rows = np.flatnonzero((groups == group) & (labels == 1))
        first = rows[0]
        alerted = eligible[rows] & (p[rows] >= threshold)
        found.append({
            "start_utc": frame["forecast_time_utc"].iloc[first].isoformat(),
            "blocks": int(len(rows)),
            "max_kp_thirds": int(frame["kp_thirds"].iloc[rows].max()),
            "blocks_with_forecast": int(eligible[rows].sum()),
            "max_probability": None if np.isnan(p[rows]).all() else float(np.nanmax(p[rows])),
            "onset_probability": None if np.isnan(p[first]) else float(p[first]),
            "alerted": bool(alerted.any()),
            "onset_alerted": bool(alerted[0]),
        })
    return found


def feature_agreement(omni, solar1, names=FEATURES_V3):
    """Agreement of the features (default: the 8 of v3) on blocks where both sources have a forecast."""
    result = {}
    for name in names:
        a, b = omni[name].to_numpy(float), solar1[name].to_numpy(float)
        ok = np.isfinite(a) & np.isfinite(b)
        with np.errstate(invalid="ignore", divide="ignore"):
            ratio = b[ok] / a[ok]
        ratio = ratio[np.isfinite(ratio)]
        result[name] = {
            "blocks": int(ok.sum()),
            "correlation": float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 2 else None,
            "median_solar1_to_omni_ratio": float(np.median(ratio)) if len(ratio) else None,
        }
    return result


def run(spark, plan_path, omni_cache, raw, kp_dir, output):
    report_path = output / "report.json"
    if report_path.exists():
        raise FileExistsError(f"{report_path} exists: the 2026 test runs once")
    from pyspark.ml import PipelineModel

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    selection = check_model(plan)
    plan_v3 = selection["plan"]
    threshold = selection["validation_policy_metrics"]["probability_threshold"]
    acceptance = plan_v3["alert_policy"]["acceptance"]
    model = PipelineModel.load((Path(plan["model"]["path"]) / "pipeline").resolve().as_uri())

    report = {"created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
              "plan": {"path": str(plan_path), "sha256": sha256(plan_path),
                       "fixed_before_results_utc": plan["fixed_before_results_utc"]},
              "model": {"version": selection["model_version"], "threshold": threshold,
                        "coverage_rule": selection["coverage_rule"]},
              "sources": {}}
    frames = {}
    for source in ("omni", "solar1"):
        start, end = period(plan, source)
        if source == "omni":
            features, inputs = omni_features(spark, omni_cache, start, end)
            name = table_v3.WIND_SOURCE
        else:
            features, inputs = solar1_features(spark, raw, start, end)
            name = SOLAR1_SOURCE
        rows, files = table_v3.read_labels(kp_dir, start, end)
        labels = spark.createDataFrame(rows, "forecast_time_utc TIMESTAMP, kp_thirds INT")
        frame, missing = scored_table(spark, model, plan_v3, features, labels, start, end, name)
        eligible = v3.covered(frame, plan_v3) & np.isfinite(frame["p"].to_numpy())
        days = (end - start) / timedelta(days=1)
        frames[source] = (frame, eligible)
        report["sources"][source] = {
            "forecast_times_utc": [start.isoformat(), end.isoformat()], "days": days,
            "inputs": inputs, "labels": {"files": files, "blocks_without_label": missing},
            "metrics": metrics(frame, eligible, threshold, days, acceptance),
            "periods": {name: period_metrics(frame, eligible, threshold, acceptance, bounds)
                        for name, bounds in plan["sources"][source].get("periods_utc", {}).items()},
            "episodes": episodes(frame, eligible, threshold),
        }
        m = report["sources"][source]["metrics"]
        print(source, {k: m[k] for k in ("average_precision", "no_skill_average_precision", "false_alert_blocks_per_30_days",
                                         "episode_recall", "onset_recall", "forecast_coverage", "meets_acceptance")}, flush=True)

    omni, omni_ok = frames["omni"]
    solar1, solar1_ok = frames["solar1"]
    joined = omni.assign(ok=omni_ok).merge(solar1.assign(ok=solar1_ok), on="epoch", suffixes=("_omni", "_solar1"))
    both = (joined["ok_omni"] & joined["ok_solar1"]).to_numpy()
    days = report["sources"]["solar1"]["days"]
    same = {}
    for source in ("omni", "solar1"):
        part = joined[["epoch", f"{LABEL}_{source}", f"p_{source}"]].rename(
            columns={f"{LABEL}_{source}": LABEL, f"p_{source}": "p"})
        same[source] = metrics(part, both, threshold, days, acceptance)
    periods = {}
    for name, bounds in plan["sources"]["solar1"]["periods_utc"].items():
        periods[name] = {source: period_metrics(
            joined[["epoch", f"forecast_time_utc_{source}", f"{LABEL}_{source}", f"p_{source}"]].rename(columns={
                f"forecast_time_utc_{source}": "forecast_time_utc", f"{LABEL}_{source}": LABEL, f"p_{source}": "p"}),
            both, threshold, acceptance, bounds) for source in ("omni", "solar1")}
    report["same_blocks"] = {
        "blocks_with_both_forecasts": int(both.sum()),
        "metrics": same,
        "periods": periods,
        "feature_agreement": feature_agreement(
            joined.loc[both, [f"{f}_omni" for f in FEATURES_V3]].rename(columns=lambda c: c[:-5]),
            joined.loc[both, [f"{f}_solar1" for f in FEATURES_V3]].rename(columns=lambda c: c[:-7])),
    }
    report["caveats"] = plan["caveats"]
    output.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=Path(__file__).with_name("kp_test_plan_v3_2026.json"))
    parser.add_argument("--omni-cache", type=Path, default=Path("data/processed/omni-1min-test"))
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--kp-dir", type=Path, default=Path("data/raw/kp-gfz"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-test-2026"))
    args = parser.parse_args()
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.appName("kp-g1-v3 test 2026").master("local[4]")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .config("spark.ui.enabled", "false")
             .getOrCreate())
    run(spark, args.plan, args.omni_cache, args.raw_dir, args.kp_dir, args.output)
    print(f"Report: {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
