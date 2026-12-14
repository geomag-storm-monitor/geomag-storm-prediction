"""Versioned input and output definitions for the historical Kp table."""

from datetime import timedelta

from pyspark.sql.types import DoubleType, StructField, StructType, TimestampType

SCHEMA_VERSION = "kp-training-v1"
BLOCK_HOURS = 3
BLOCK = timedelta(hours=BLOCK_HOURS)
G1_KP_THIRDS = 14
MODEL_FEATURE_VERSION = "kp-features-v2"
BZ_FEATURES = ("bz_min_nt", "bz_negative_minutes", "bz_recent_60_mean_nt", "bz_recent_60_minutes")
MINUTE_VALUES = {
    "bz_gsm_nt": ("bz_gsm_mean_nt", "bz_minutes"),
    "speed_km_s": ("speed_mean_km_s", "speed_minutes"),
    "density_cm3": ("density_mean_cm3", "density_minutes"),
}
MEASUREMENT_SCHEMA = StructType([
    StructField("measurement_time_utc", TimestampType()), # kiedy satelita wykonałą pomiar
    StructField("received_at_utc", TimestampType()), # kiedy system odebrał pomiar
    *[StructField(name, DoubleType()) for name in MINUTE_VALUES],
])

# kp-features-v3 (#44): the 8 features chosen in #45 (docs/data/kp-feature-importance.md),
# for a forecast time t from the input window [t - 3 h, t) at L1 measurement time.
#   newell_mean, newell_last60_mean: Newell coupling v^(4/3) BT^(2/3) sin^(8/3)(theta/2),
#     BT = sqrt(By^2 + Bz^2), theta = atan2(By_GSM, Bz_GSM), v in km/s, B in nT; mean over
#     the window and over its last 60 minutes [t - 60 min, t)
#   pressure_max_npa: largest 1.6726e-6 * n * v^2, nPa
#   speed_max_km_s: largest proton speed, km/s
#   ey_max_mv_m, ey_mean_mv_m: v * max(0, -Bz) * 1e-3, mV/m
#   doy_cos, ut_cos: cos(2 pi * day of year of t / 365.25), cos(2 pi * UTC hour of t / 24)
# A coupling value exists only for minutes that have all its inputs. Counts are minutes
# with a valid Bz and with a valid speed; without such minutes the values are null.
# Joint counts are minutes with all inputs of a coupling value: newell_minutes with Bz, By
# and speed (these minutes also have Ey), pressure_minutes with density and speed. The
# coverage rule of kp-g1-v3 uses them (decision of 2026-12-14 after the #45 review); they
# are not model inputs.
FEATURE_VERSION_V3 = "kp-features-v3"
COUPLING_MINUTE_VALUES = ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3")
FEATURES_V3 = (
    "newell_mean", "newell_last60_mean", "pressure_max_npa", "doy_cos",
    "speed_max_km_s", "ey_max_mv_m", "ut_cos", "ey_mean_mv_m",
)
COUNTS_V3 = ("bz_minutes", "plasma_minutes")
JOINT_COUNTS_V3 = ("newell_minutes", "pressure_minutes")
# The training table built from these features (ml/training/build_kp_table_v3.py).
TRAINING_SCHEMA_V3 = "kp-training-v3"
TRAINING_COLUMNS_V3 = (
    "forecast_time_utc", "input_start_utc", "target_end_utc",
    *FEATURES_V3, *COUNTS_V3, *JOINT_COUNTS_V3,
    "kp_thirds", "label_g1_plus", "feature_version", "wind_source", "kp_source", "is_simulated",
)
# kp-features-v4 (#48, ml/training/kp_model_plan_v4.json): kp-features-v3 with the three
# maxima replaced by the 0.95 percentile of the same minute values in [t - 3 h, t):
#   pressure_p95_npa (nPa), speed_p95_km_s (km/s), ey_p95_mv_m (mV/m).
# The percentile is exact, with linear interpolation between the sorted minute values (Spark
# SQL percentile, numpy method "linear"); null minutes are left out. Single spikes of a few
# minutes do not raise it; a level held for more than about 5% of the minutes does. The other
# 5 features, the counts and the joint counts are those of kp-features-v3.
FEATURE_VERSION_V4 = "kp-features-v4"
PERCENTILE_V4 = 0.95
PEAKS_V4 = {
    "pressure_max_npa": "pressure_p95_npa",
    "speed_max_km_s": "speed_p95_km_s",
    "ey_max_mv_m": "ey_p95_mv_m",
}
FEATURES_V4 = tuple(PEAKS_V4.get(name, name) for name in FEATURES_V3)
COUNTS_V4 = COUNTS_V3
JOINT_COUNTS_V4 = JOINT_COUNTS_V3
TRAINING_SCHEMA_V4 = "kp-training-v4"
TRAINING_COLUMNS_V4 = tuple(PEAKS_V4.get(name, name) for name in TRAINING_COLUMNS_V3)
LABEL_SCHEMA = "forecast_time_utc TIMESTAMP, kp_thirds INT"
TRAINING_COLUMNS = (
    "forecast_time_utc", "input_start_utc", "target_end_utc",
    *(mean for mean, _ in MINUTE_VALUES.values()),
    *(count for _, count in MINUTE_VALUES.values()),
    "kp_thirds", "label_g1_plus", "wind_source", "kp_source",
    "availability_basis", "is_simulated",
)
