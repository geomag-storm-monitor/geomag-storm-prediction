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
LABEL_SCHEMA = "forecast_time_utc TIMESTAMP, kp_thirds INT"
TRAINING_COLUMNS = (
    "forecast_time_utc", "input_start_utc", "target_end_utc",
    *(mean for mean, _ in MINUTE_VALUES.values()),
    *(count for _, count in MINUTE_VALUES.values()),
    "kp_thirds", "label_g1_plus", "wind_source", "kp_source",
    "availability_basis", "is_simulated",
)
