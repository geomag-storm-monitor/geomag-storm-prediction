"""Rebuild additional Bz features from the pinned DSCOVR archive."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession

from ml.training.build_kp_table import extract_inputs, forecast_bounds
from packages.contracts.src.kp import MEASUREMENT_SCHEMA, MODEL_FEATURE_VERSION
from packages.features.src.kp import summarize_bz


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/raw/kp-history/manifest.json"))
    parser.add_argument("--cache", type=Path, default=Path("data/raw/kp-history"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-bz-features"))
    args = parser.parse_args()
    raw_manifest = args.manifest.read_bytes()
    manifest = json.loads(raw_manifest)
    start, end = forecast_bounds(manifest)
    manifest["inputs"] = [entry for entry in manifest["inputs"] if entry["product"] == "m1m"]
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    spark = (SparkSession.builder.appName("Build Kp Bz features")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "12").getOrCreate())
    try:
        with TemporaryDirectory(dir=output.parent) as temp:
            work = Path(temp)
            extract_inputs(manifest, args.cache.resolve(), work, start, end)
            minutes = spark.read.schema(MEASUREMENT_SCHEMA).json((work / "measurements").as_uri())
            result = work / "result"
            result.mkdir()
            summarize_bz(minutes).write.parquet((result / "features.parquet").as_uri())
            (result / "metadata.json").write_text(json.dumps({
                "version": MODEL_FEATURE_VERSION,
                "manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
                "spark_version": spark.version,
                "start_utc": start.isoformat(), "end_exclusive_utc": end.isoformat(),
            }, indent=2) + "\n", encoding="utf-8")
            result.rename(output)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
