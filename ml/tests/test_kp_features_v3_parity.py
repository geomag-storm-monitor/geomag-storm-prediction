"""kp-features-v3 in Spark gives the values the #45 analysis selected the features on.

The same synthetic minutes go through the numpy code of ml/evaluation/kp_feature_pool.py and
through packages/features (as separate magnetic field and plasma messages, as live). The
values are made up; only the agreement of the two computations is tested.
"""

import math
import unittest
from datetime import datetime, timedelta, timezone

import numpy as np
from pyspark.sql import SparkSession, functions as F

from ml.evaluation import kp_feature_pool as pool
from packages.contracts.src.kp import COUNTS_V3, FEATURES_V3, JOINT_COUNTS_V3
from packages.features.src.kp import features_v3

FIRST = datetime(2025, 12, 31, 18, tzinfo=timezone.utc)  # crosses a year and a day
BLOCKS, MINUTES = 8, pool.BLOCK_MINUTES
SCHEMA = ("measurement_time_utc TIMESTAMP, bz_gsm_nt DOUBLE, by_gsm_nt DOUBLE, "
          "speed_km_s DOUBLE, density_cm3 DOUBLE")


def synthetic_minutes(seed=7):
    """(blocks, 180) arrays with gaps; some blocks lack whole fields."""
    rng = np.random.default_rng(seed)
    shape = (BLOCKS, MINUTES)
    m = {
        "bz_gsm_nt": rng.normal(-2, 6, shape),
        "by_gsm_nt": rng.normal(0, 5, shape),
        "speed_km_s": rng.uniform(300, 900, shape),
        "density_cm3": rng.uniform(1, 30, shape),
    }
    for name, x in m.items():
        x[rng.random(shape) < 0.15] = np.nan
    m["speed_km_s"][1] = np.nan        # no plasma at all
    m["density_cm3"][2] = np.nan       # speed without density
    m["by_gsm_nt"][3] = np.nan         # an old feed without By
    m["bz_gsm_nt"][4, :150] = np.nan   # data only in the last 30 minutes
    for x in m.values():               # block 5 has nothing
        x[5] = np.nan
    return m


def numpy_features(m, times):
    """The 8 features and the counts as the #45 code computes them."""
    nan = np.full(m["bz_gsm_nt"].shape, np.nan)
    arrays = {name: m.get(name, nan) for name in pool.MINUTE_FIELDS}
    found = pool.window_features(arrays, arrays)  # the previous window is not used here
    found.update(pool.index_features(times, {}, 0, np.full(1, np.nan), np.full(1, np.nan)))
    found["bz_minutes"] = np.round(found["bz_fraction"] * MINUTES)
    found["plasma_minutes"] = np.round(found["plasma_fraction"] * MINUTES)
    ok = {name: np.isfinite(arrays[name]) for name in ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3")}
    found["newell_minutes"] = (ok["bz_gsm_nt"] & ok["by_gsm_nt"] & ok["speed_km_s"]).sum(axis=1)
    found["pressure_minutes"] = (ok["density_cm3"] & ok["speed_km_s"]).sum(axis=1)
    return found


def messages(m, times):
    """Rows of separate mag and plasma messages; NaN becomes a missing value."""
    def value(x):
        return None if math.isnan(x) else float(x)

    rows = []
    for block, end in enumerate(times):
        for minute in range(MINUTES):
            at = end - timedelta(minutes=MINUTES - minute)
            bz, by, v, n = (value(m[k][block, minute])
                            for k in ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3"))
            if bz is not None or by is not None:
                rows.append((at, bz, by, None, None))
            if v is not None or n is not None:
                rows.append((at + timedelta(seconds=20), None, None, v, n))  # own time stamp
    return rows


class ParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("kp-features-v3 parity")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false")
                     .getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_spark_matches_the_analysis_code(self):
        times = [FIRST + timedelta(hours=3 * (k + 1)) for k in range(BLOCKS)]
        m = synthetic_minutes()
        expected = numpy_features(m, times)
        frame = self.spark.createDataFrame(messages(m, times), SCHEMA)
        found = {row.time: row for row in features_v3(frame).withColumn(
            "time", F.date_format("forecast_time_utc", "yyyy-MM-dd'T'HH:mm")).collect()}

        for block, end in enumerate(times):
            row = found.get(end.strftime("%Y-%m-%dT%H:%M"))
            with self.subTest(block=block):
                if row is None:  # Spark has no row for a window without measurements
                    self.assertEqual((expected["bz_minutes"][block], expected["plasma_minutes"][block]), (0, 0))
                    continue
                for name in (*COUNTS_V3, *JOINT_COUNTS_V3):
                    self.assertEqual(row[name], int(expected[name][block]), name)
                for name in FEATURES_V3:
                    want, got = float(expected[name][block]), row[name]
                    if math.isnan(want):
                        self.assertIsNone(got, name)
                    else:
                        self.assertTrue(math.isclose(got, want, rel_tol=1e-9, abs_tol=1e-12),
                                        f"{name}: {got} != {want}")
        self.assertNotIn(times[5].strftime("%Y-%m-%dT%H:%M"), found)


if __name__ == "__main__":
    unittest.main()
